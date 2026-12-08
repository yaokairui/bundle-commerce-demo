from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import UUID4, BaseModel, Field, field_validator

from app.config import PayMode

PHONE_RE = re.compile(r"^(?:1[3-9]\d{9}|1000000\d{4})$")


# ---------- 公共 / H5 ----------

class PackageItemOut(BaseModel):
    product_id: int
    sku_code: str
    product_name: str
    product_spec: str
    quantity: int
    unit_price: int = 0
    is_gift: bool = False
    gift_note: str | None = None
    image_url: str | None = None


class PackageH5Out(BaseModel):
    id: int
    scene: str
    title: str
    subtitle: str | None = None
    cover_image: str | None = None
    detail_html: str | None = None
    original_price: int
    sale_price: int
    gift_value: int
    max_sales_limit: int | None = None
    remaining_seats: int | None = None
    available_stock: int
    regular_count: int
    gift_count: int
    sort_order: int
    items: list[PackageItemOut]


class OrderSelectionIn(BaseModel):
    package_id: int = Field(..., gt=0)
    quantity: int = Field(..., ge=1, le=99)


class CreateOrderIn(BaseModel):
    items: list[OrderSelectionIn] = Field(..., min_length=1)
    receiver_name: str = Field(..., min_length=1, max_length=64)
    receiver_phone: str = Field(..., min_length=11, max_length=20)
    receiver_region: str = Field(..., min_length=2, max_length=128)
    receiver_address: str = Field(..., min_length=2, max_length=255)
    remark: str | None = Field(default=None, max_length=500)
    sale_id: str | None = Field(default=None, max_length=64)
    live_id: str | None = Field(default=None, max_length=64)

    @field_validator("receiver_phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        cleaned = re.sub(r"[\s-]", "", v)
        if not PHONE_RE.match(cleaned):
            raise ValueError("请输入正确的 11 位中国大陆手机号")
        return cleaned


class OrderItemH5Out(BaseModel):
    package_id: int
    package_title: str
    package_quantity: int
    product_id: int
    product_name: str
    product_spec: str
    quantity: int
    is_gift: bool = False
    gift_note: str | None = None


class AnonymousLoginIn(BaseModel):
    device_id: UUID4
    saleId: str | None = Field(default=None, max_length=64)
    liveId: str | None = Field(default=None, max_length=64)
    scene: str | None = Field(default=None, max_length=32)


class ClaimPaidIn(BaseModel):
    pay_channel: Literal["wechat", "alipay"] | None = None


class ConfirmPaidIn(BaseModel):
    transaction_id: str | None = Field(default=None, max_length=128)


class OrderH5Out(BaseModel):
    order_no: str
    status: str
    scene: str | None = None
    total_amount: int
    pay_amount: int
    sale_id: str | None = None
    live_id: str | None = None
    receiver_name: str
    receiver_phone: str
    receiver_region: str
    receiver_address: str
    remark: str | None = None
    bonus_gift_note: str | None = None
    pay_mode: PayMode
    pay_proof_url: str | None = None
    pay_claimed_at: datetime | None = None
    pay_review_note: str | None = None
    pay_channel: str | None = None
    express_company: str | None = None
    tracking_no: str | None = None
    paid_at: datetime | None = None
    shipped_at: datetime | None = None
    created_at: datetime
    items: list[OrderItemH5Out]


class CreateOrderOut(BaseModel):
    order: OrderH5Out
    pay_params: dict[str, Any]


class MockPayConfirmIn(BaseModel):
    order_no: str = Field(..., min_length=6, max_length=64)


class H5UserProfileOut(BaseModel):
    openid: str
    first_sale_id: str | None = None
    last_receiver_name: str | None = None
    last_receiver_phone: str | None = None
    last_receiver_region: str | None = None
    last_receiver_address: str | None = None


class PaymentSettingsIn(BaseModel):
    payment_qr_url: str = Field(default="", max_length=255)
    payment_qr_alipay_url: str = Field(default="", max_length=255)
    payment_tip: str = Field(default="", max_length=500)


class PaymentSettingsOut(PaymentSettingsIn):
    pay_mode: PayMode


class PublicConfigOut(PaymentSettingsOut):
    mock_mode: bool
    company_name: str
    company_license_info: str
    service_phone: str
    app_domain: str


# ---------- Admin ----------

class AdminLoginIn(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class AdminChangePasswordIn(BaseModel):
    old_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)


class AdminUserOut(BaseModel):
    id: int
    username: str
    display_name: str
    role: str


class AdminLoginOut(BaseModel):
    token: str
    user: AdminUserOut


class ProductIn(BaseModel):
    sku_code: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    spec: str = Field(..., min_length=1, max_length=128)
    retail_price: int = Field(..., ge=0)
    internal_settlement_price: int = Field(..., ge=0)
    stock: int = Field(..., ge=0)
    image_url: str | None = Field(default="", max_length=512)
    status: str = Field(default="ON", pattern="^(ON|OFF)$")


class ProductAdminOut(BaseModel):
    id: int
    sku_code: str
    name: str
    spec: str
    retail_price: int
    internal_settlement_price: int | None = None
    stock: int
    image_url: str | None = None
    status: str
    created_at: datetime


class PackageItemIn(BaseModel):
    product_id: int = Field(..., gt=0)
    quantity: int = Field(..., ge=1, le=999)
    is_gift: bool = False
    gift_note: str | None = Field(default=None, max_length=128)


class PackageIn(BaseModel):
    scene: str = Field(default="PRIVATE_FAMILY", pattern="^(PRIVATE_FAMILY|WELLNESS_STORE|WHOLESALE)$")
    title: str = Field(..., min_length=1, max_length=128)
    subtitle: str | None = Field(default="", max_length=255)
    cover_image: str | None = Field(default="", max_length=512)
    detail_html: str | None = Field(default="")
    original_price: int = Field(..., ge=0)
    sale_price: int = Field(..., gt=0)
    gift_value: int = Field(default=0, ge=0)
    max_sales_limit: int | None = Field(default=None, ge=1)
    campaign_id: int | None = None
    sort_order: int = Field(default=0)
    status: str = Field(default="ON", pattern="^(ON|OFF)$")
    items: list[PackageItemIn] = Field(..., min_length=1)


class SalesRepIn(BaseModel):
    sale_code: str | None = Field(default=None, max_length=64)
    name: str = Field(..., min_length=1, max_length=64)
    phone: str | None = Field(default="", max_length=32)
    department: str | None = Field(default="", max_length=64)
    status: str = Field(default="ACTIVE", pattern="^(ACTIVE|DISABLED)$")


class CampaignIn(BaseModel):
    live_code: str | None = Field(default=None, max_length=64)
    title: str = Field(..., min_length=1, max_length=128)
    banner_url: str | None = Field(default="", max_length=512)
    status: str = Field(default="ACTIVE", pattern="^(ACTIVE|DISABLED)$")


class ShipOrderIn(BaseModel):
    express_company: str = Field(..., min_length=1, max_length=64)
    tracking_no: str = Field(..., min_length=3, max_length=128)


class ReasonIn(BaseModel):
    reason: str = Field(..., min_length=1, max_length=255)
