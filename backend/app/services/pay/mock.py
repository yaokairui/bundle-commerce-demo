from __future__ import annotations

import secrets
import time

from app.services.pay.base import PrepayResult, QueryOrderResult


class MockPayProvider:
    mode = "mock"

    async def create_jsapi_prepay(
        self,
        order_no: str,
        description: str,
        amount_fen: int,
        openid: str,
    ) -> PrepayResult:
        prepay_id = f"mock_prepay_{order_no}_{secrets.token_hex(4)}"
        return PrepayResult(
            prepay_id=prepay_id,
            jsapi_params={
                "mock": True,
                "orderNo": order_no,
                "amountFen": amount_fen,
                "description": description,
                "timeStamp": str(int(time.time())),
                "nonceStr": secrets.token_hex(16),
                "package": f"prepay_id={prepay_id}",
                "signType": "RSA",
                "paySign": "MOCK_SIGNATURE",
            },
            mode=self.mode,
        )

    async def query_order(self, order_no: str) -> QueryOrderResult:
        # Mock 模式下以本地数据库状态为准，外部返回 NOTPAY 表示未在真实微信侧完成支付
        return QueryOrderResult(trade_state="NOTPAY", raw={"mock": True, "order_no": order_no})

    async def close_order(self, order_no: str) -> None:
        return None
