from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.entities import AppSetting
from app.schemas.schemas import PaymentSettingsIn, PaymentSettingsOut

DEFAULT_PAYMENT_SETTINGS = {
    "payment_qr_url": "/pay-qr-wechat.png",
    "payment_qr_alipay_url": "/pay-qr-alipay.png",
    "payment_tip": "模拟付款流程 · 演示码不收款。付款备注示例：{phone_tail}",
}
UPLOADED_IMAGE_URL = re.compile(r"/uploads/[0-9a-f]{32}\.(?:jpg|jpeg|png|webp|gif)")


async def read_payment_settings(session: AsyncSession) -> PaymentSettingsOut:
    query = select(AppSetting).where(AppSetting.key.in_(DEFAULT_PAYMENT_SETTINGS))
    overrides = {setting.key: setting.value for setting in await session.scalars(query) if setting.value}
    return PaymentSettingsOut(
        **(DEFAULT_PAYMENT_SETTINGS | overrides),
        pay_mode=get_settings().effective_pay_mode,
    )


async def write_payment_settings(
    session: AsyncSession, settings: PaymentSettingsIn
) -> PaymentSettingsOut:
    values = {key: value.strip() for key, value in settings.model_dump().items()}
    for key in ("payment_qr_url", "payment_qr_alipay_url"):
        url = values[key]
        if url and url != DEFAULT_PAYMENT_SETTINGS[key] and not UPLOADED_IMAGE_URL.fullmatch(url):
            raise ValueError("请先上传收款码图片")

    rows = [{"key": key, "value": value} for key, value in values.items()]
    if session.get_bind().dialect.name == "mysql":
        stmt = mysql_insert(AppSetting).values(rows)
        stmt = stmt.on_duplicate_key_update(value=stmt.inserted.value)
    else:
        stmt = sqlite_insert(AppSetting).values(rows)
        stmt = stmt.on_conflict_do_update(index_elements=["key"], set_={"value": stmt.excluded.value})

    await session.execute(stmt)
    await session.commit()
    return await read_payment_settings(session)
