from app.services.pay.base import PrepayResult, QueryOrderResult


class QrCodePayProvider:
    mode = "qrcode"

    async def create_jsapi_prepay(
        self,
        order_no: str,
        description: str,
        amount_fen: int,
        openid: str,
    ) -> PrepayResult:
        return PrepayResult(
            prepay_id=None,
            jsapi_params={
                "qrcode": True,
                "orderNo": order_no,
                "amountFen": amount_fen,
                "description": description,
            },
            mode=self.mode,
        )

    async def query_order(self, order_no: str) -> QueryOrderResult:
        return QueryOrderResult(trade_state="NOTPAY")

    async def close_order(self, order_no: str) -> None:
        return None
