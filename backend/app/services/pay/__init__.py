from __future__ import annotations

from app.config import PayMode, get_settings
from app.services.pay.base import PayProvider
from app.services.pay.mock import MockPayProvider
from app.services.pay.qrcode import QrCodePayProvider
from app.services.pay.wechat_v3 import WechatPayV3Provider


def get_pay_provider(mode: PayMode | None = None) -> PayProvider:
    settings = get_settings()
    mode = mode or settings.effective_pay_mode
    if mode == "qrcode":
        return QrCodePayProvider()
    if mode == "mock":
        return MockPayProvider()
    return WechatPayV3Provider(settings)
