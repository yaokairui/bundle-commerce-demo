from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models.entities import PaymentLog
from app.services.order_service import OrderError, mark_order_paid
from app.services.pay.wechat_v3 import WechatPayV3Provider

router = APIRouter()


@router.post("/pay/wechat/notify")
async def wechat_pay_notify(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """
    微信支付 API v3 异步回调接口：
    1. 记录原始回调报文到 payment_logs
    2. 验证 Wechatpay-Signature（微信支付公钥 / 平台证书）
    3. AEAD_AES_256_GCM 解密 resource
    4. 校验 mchid 与 trade_state == SUCCESS
    5. 调用幂等 mark_order_paid
    """
    raw_body = (await request.body()).decode("utf-8", errors="replace")
    timestamp = request.headers.get("Wechatpay-Timestamp", "")
    nonce = request.headers.get("Wechatpay-Nonce", "")
    signature = request.headers.get("Wechatpay-Signature", "")
    serial = request.headers.get("Wechatpay-Serial", "")

    settings = get_settings()
    provider = WechatPayV3Provider(settings)

    db.add(
        PaymentLog(
            order_no=None,
            direction="NOTIFY",
            payload=raw_body[:8000],
            status_code=200,
            note=f"serial={serial}",
        )
    )
    await db.commit()

    if not provider.verify_notify_signature(timestamp, nonce, raw_body, signature, serial=serial):
        return JSONResponse(status_code=401, content={"code": "FAIL", "message": "验签失败"})

    try:
        envelope = json.loads(raw_body)
        resource = envelope["resource"]
        decrypted = provider.decrypt_notify_resource(resource)
    except Exception as exc:
        return JSONResponse(status_code=400, content={"code": "FAIL", "message": f"报文解密失败: {exc}"})

    if settings.wechat_pay_mch_id and decrypted.get("mchid") != settings.wechat_pay_mch_id:
        return JSONResponse(status_code=400, content={"code": "FAIL", "message": "商户号不匹配"})

    if decrypted.get("trade_state") != "SUCCESS":
        return JSONResponse(status_code=200, content={"code": "SUCCESS", "message": "已忽略非成功状态"})

    order_no = decrypted.get("out_trade_no")
    transaction_id = decrypted.get("transaction_id")
    amount_total = (decrypted.get("amount") or {}).get("total")
    success_time = decrypted.get("success_time")

    paid_at = datetime.now(timezone.utc)
    if success_time:
        try:
            paid_at = datetime.fromisoformat(success_time.replace("Z", "+00:00"))
        except ValueError:
            pass

    try:
        await mark_order_paid(
            db,
            order_no=str(order_no),
            transaction_id=str(transaction_id),
            amount_fen=int(amount_total),
            paid_at=paid_at,
            expected_mode="wechat_v3",
        )
    except OrderError as exc:
        return JSONResponse(status_code=exc.status_code, content={"code": "FAIL", "message": exc.message})

    return JSONResponse(status_code=200, content={"code": "SUCCESS", "message": "成功"})
