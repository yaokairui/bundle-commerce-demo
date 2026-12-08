from __future__ import annotations

import base64
import json
import secrets
import time
from pathlib import Path
from typing import Any

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import Settings, get_settings
from app.services.pay.base import PrepayResult, QueryOrderResult

WECHAT_PAY_API_BASE = "https://api.mch.weixin.qq.com"


class WechatPayError(Exception):
    pass


class WechatPayV3Provider:
    """
    微信支付 API v3 直连 JSAPI 实现：
    - 请求签名: WECHATPAY2-SHA256-RSA2048
    - 回调验签: 优先微信支付公钥 (PUB_KEY_ID_...)，同时兼容平台证书 PEM
    - 报文解密: AEAD_AES_256_GCM
    """

    mode = "wechat_v3"

    def __init__(
        self,
        settings: Settings | None = None,
        private_key_pem: bytes | None = None,
        public_key_pem: bytes | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._private_key_pem = private_key_pem
        self._public_key_pem = public_key_pem

    def _load_private_key(self) -> rsa.RSAPrivateKey:
        pem = self._private_key_pem
        if pem is None:
            path = Path(self._settings.wechat_pay_private_key_path)
            if not path.exists():
                raise WechatPayError(f"商户私钥文件不存在: {path}")
            pem = path.read_bytes()
        key = serialization.load_pem_private_key(pem, password=None)
        if not isinstance(key, rsa.RSAPrivateKey):
            raise WechatPayError("商户私钥不是 RSA 私钥")
        return key

    def _load_verify_public_key(self) -> rsa.RSAPublicKey:
        pem = self._public_key_pem
        if pem is None:
            path = Path(self._settings.wechat_pay_public_key_path)
            if not path.exists():
                raise WechatPayError(f"微信支付验签公钥/证书文件不存在: {path}")
            pem = path.read_bytes()

        if b"BEGIN CERTIFICATE" in pem:
            cert = x509.load_pem_x509_certificate(pem)
            pub = cert.public_key()
        else:
            pub = serialization.load_pem_public_key(pem)

        if not isinstance(pub, rsa.RSAPublicKey):
            raise WechatPayError("验签公钥不是 RSA 公钥")
        return pub

    def sign_message(self, message: str) -> str:
        private_key = self._load_private_key()
        signature = private_key.sign(
            message.encode("utf-8"),
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
        return base64.b64encode(signature).decode("utf-8")

    def build_authorization_header(
        self,
        method: str,
        url_path: str,
        body: str,
        timestamp: str | None = None,
        nonce: str | None = None,
    ) -> str:
        ts = timestamp or str(int(time.time()))
        nc = nonce or secrets.token_hex(16)
        message = f"{method.upper()}\n{url_path}\n{ts}\n{nc}\n{body}\n"
        signature = self.sign_message(message)
        return (
            f'WECHATPAY2-SHA256-RSA2048 mchid="{self._settings.wechat_pay_mch_id}",'
            f'nonce_str="{nc}",'
            f'signature="{signature}",'
            f'timestamp="{ts}",'
            f'serial_no="{self._settings.wechat_pay_cert_serial_no}"'
        )

    def verify_notify_signature(
        self,
        timestamp: str,
        nonce: str,
        body: str,
        signature_b64: str,
        serial: str | None = None,
    ) -> bool:
        expected_serial = self._settings.wechat_pay_public_key_id.strip()
        if expected_serial and serial and serial != expected_serial:
            # 若配置了公钥 ID，必须与报文头 Wechatpay-Serial 匹配
            return False
        message = f"{timestamp}\n{nonce}\n{body}\n".encode("utf-8")
        try:
            pub_key = self._load_verify_public_key()
            sig_bytes = base64.b64decode(signature_b64)
            pub_key.verify(sig_bytes, message, padding.PKCS1v15(), hashes.SHA256())
            return True
        except Exception:
            return False

    def decrypt_notify_resource(self, resource: dict[str, Any]) -> dict[str, Any]:
        api_v3_key = self._settings.wechat_pay_api_v3_key.encode("utf-8")
        if len(api_v3_key) != 32:
            raise WechatPayError("WECHAT_PAY_API_V3_KEY 必须为 32 字节")
        nonce = resource["nonce"].encode("utf-8")
        ciphertext = base64.b64decode(resource["ciphertext"])
        associated_data = (resource.get("associated_data") or "").encode("utf-8")
        aesgcm = AESGCM(api_v3_key)
        plaintext = aesgcm.decrypt(nonce, ciphertext, associated_data)
        return json.loads(plaintext.decode("utf-8"))

    def build_jsapi_pay_params(self, prepay_id: str) -> dict[str, Any]:
        ts = str(int(time.time()))
        nonce = secrets.token_hex(16)
        package = f"prepay_id={prepay_id}"
        app_id = self._settings.wechat_mp_app_id
        message = f"{app_id}\n{ts}\n{nonce}\n{package}\n"
        pay_sign = self.sign_message(message)
        return {
            "mock": False,
            "appId": app_id,
            "timeStamp": ts,
            "nonceStr": nonce,
            "package": package,
            "signType": "RSA",
            "paySign": pay_sign,
        }

    async def _request(self, method: str, url_path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False) if payload is not None else ""
        auth = self.build_authorization_header(method, url_path, body)
        headers = {
            "Authorization": auth,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "bundle-commerce-demo/1.0",
        }
        if self._settings.wechat_pay_public_key_id:
            headers["Wechatpay-Serial"] = self._settings.wechat_pay_public_key_id

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.request(
                method=method,
                url=f"{WECHAT_PAY_API_BASE}{url_path}",
                content=body.encode("utf-8") if body else None,
                headers=headers,
            )
        if resp.status_code == 204:
            return {}
        if resp.status_code >= 400:
            raise WechatPayError(f"微信支付接口错误 HTTP {resp.status_code}: {resp.text}")
        return resp.json()

    async def create_jsapi_prepay(
        self,
        order_no: str,
        description: str,
        amount_fen: int,
        openid: str,
    ) -> PrepayResult:
        payload = {
            "appid": self._settings.wechat_mp_app_id,
            "mchid": self._settings.wechat_pay_mch_id,
            "description": description[:120],
            "out_trade_no": order_no,
            "notify_url": self._settings.wechat_pay_notify_url,
            "amount": {"total": amount_fen, "currency": "CNY"},
            "payer": {"openid": openid},
        }
        data = await self._request("POST", "/v3/pay/transactions/jsapi", payload)
        prepay_id = data.get("prepay_id")
        if not prepay_id:
            raise WechatPayError(f"微信预下单未返回 prepay_id: {data}")
        return PrepayResult(
            prepay_id=prepay_id,
            jsapi_params=self.build_jsapi_pay_params(prepay_id),
            mode=self.mode,
        )

    async def query_order(self, order_no: str) -> QueryOrderResult:
        url_path = f"/v3/pay/transactions/out-trade-no/{order_no}?mchid={self._settings.wechat_pay_mch_id}"
        data = await self._request("GET", url_path)
        amount = data.get("amount") or {}
        return QueryOrderResult(
            trade_state=data.get("trade_state", "NOTPAY"),
            transaction_id=data.get("transaction_id"),
            amount_total=amount.get("total"),
            paid_at_iso=data.get("success_time"),
            raw=data,
        )

    async def close_order(self, order_no: str) -> None:
        url_path = f"/v3/pay/transactions/out-trade-no/{order_no}/close"
        await self._request("POST", url_path, {"mchid": self._settings.wechat_pay_mch_id})
