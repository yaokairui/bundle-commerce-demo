from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class PrepayResult:
    prepay_id: str | None
    jsapi_params: dict[str, Any]
    mode: str  # "mock" | "wechat_v3" | "qrcode"


@dataclass
class QueryOrderResult:
    trade_state: str  # SUCCESS | NOTPAY | CLOSED | USERPAYING | PAYERROR | REFUND
    transaction_id: str | None = None
    amount_total: int | None = None
    paid_at_iso: str | None = None
    raw: dict[str, Any] | None = None


class PayProvider(Protocol):
    mode: str

    async def create_jsapi_prepay(
        self,
        order_no: str,
        description: str,
        amount_fen: int,
        openid: str,
    ) -> PrepayResult: ...

    async def query_order(self, order_no: str) -> QueryOrderResult: ...

    async def close_order(self, order_no: str) -> None: ...
