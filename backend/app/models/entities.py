from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AdminUser(Base):
    __tablename__ = "admin_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(64), nullable=False, default="管理员")
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="admin")  # admin | shipper
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WechatUser(Base):
    __tablename__ = "wechat_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    openid: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    first_sale_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    last_receiver_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_receiver_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_receiver_region: Mapped[str | None] = mapped_column(String(128), nullable=True)
    last_receiver_address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class OAuthState(Base):
    __tablename__ = "oauth_states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    state: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    sale_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    live_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    redirect_path: Mapped[str] = mapped_column(String(255), nullable=False, default="/customer-buy")
    used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class SalesRep(Base):
    __tablename__ = "sales_reps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sale_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    department: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")  # ACTIVE | DISABLED
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    live_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    banner_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    start_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sku_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    spec: Mapped[str] = mapped_column(String(128), nullable=False)
    retail_price: Mapped[int] = mapped_column(Integer, nullable=False)  # 单位：分
    internal_settlement_price: Mapped[int] = mapped_column(Integer, nullable=False)  # 内部供货结算价（分）
    stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    image_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ON")  # ON | OFF
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class Package(Base):
    __tablename__ = "packages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    subtitle: Mapped[str | None] = mapped_column(String(255), nullable=True)
    cover_image: Mapped[str | None] = mapped_column(String(512), nullable=True)
    detail_html: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_price: Mapped[int] = mapped_column(Integer, nullable=False)  # 总货值（正装原价 + 赠品货值，分）
    sale_price: Mapped[int] = mapped_column(Integer, nullable=False)  # 正装实付原价（分）
    gift_value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 赠品货值（分）
    scene: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PRIVATE_FAMILY", index=True
    )  # PRIVATE_FAMILY | WELLNESS_STORE | WHOLESALE
    max_sales_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 限售席位
    campaign_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ON")  # ON | OFF
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    items: Mapped[list[PackageItem]] = relationship(
        "PackageItem",
        back_populates="package",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class PackageItem(Base):
    __tablename__ = "package_items"
    __table_args__ = (
        UniqueConstraint("package_id", "product_id", "is_gift", name="uq_package_product_gift"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    package_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("packages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_gift: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    gift_note: Mapped[str | None] = mapped_column(String(128), nullable=True)

    package: Mapped[Package] = relationship("Package", back_populates="items")
    product: Mapped[Product] = relationship("Product", lazy="selectin")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_orders_status_created", "status", "created_at"),
        Index("ix_orders_user_created", "openid", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_no: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("wechat_users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    openid: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    sale_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    live_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    total_amount: Mapped[int] = mapped_column(Integer, nullable=False)  # 分
    pay_amount: Mapped[int] = mapped_column(Integer, nullable=False)  # 分
    total_settlement_amount: Mapped[int] = mapped_column(Integer, nullable=False)  # 内部结算总额快照（分）

    # PENDING_PAY | PAY_REVIEW | PAID | SHIPPED | COMPLETED | CANCELLED | REFUNDED
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_PAY", index=True)

    transaction_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    prepay_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    pay_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)
    pay_proof_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pay_proof_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    pay_claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pay_review_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pay_channel: Mapped[str | None] = mapped_column(String(16), nullable=True)  # wechat | alipay
    pay_review_reminded: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    receiver_name: Mapped[str] = mapped_column(String(64), nullable=False)
    receiver_phone: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    receiver_region: Mapped[str] = mapped_column(String(128), nullable=False)
    receiver_address: Mapped[str] = mapped_column(String(255), nullable=False)
    remark: Mapped[str | None] = mapped_column(String(500), nullable=True)
    scene: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    bonus_gift_note: Mapped[str | None] = mapped_column(String(255), nullable=True)  # 活动额外赠品

    express_company: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tracking_no: Mapped[str | None] = mapped_column(String(128), nullable=True)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    cancel_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    refund_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ship_remind_level: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    submit_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    items: Mapped[list[OrderItem]] = relationship(
        "OrderItem",
        back_populates="order",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    package_id: Mapped[int] = mapped_column(Integer, nullable=False)
    package_title: Mapped[str] = mapped_column(String(128), nullable=False)
    package_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    product_name: Mapped[str] = mapped_column(String(128), nullable=False)
    product_spec: Mapped[str] = mapped_column(String(128), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)  # 折算到 SKU 的总件数
    is_gift: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # True=赠品区（¥0结算）
    gift_note: Mapped[str | None] = mapped_column(String(128), nullable=True)
    unit_retail_price: Mapped[int] = mapped_column(Integer, nullable=False)  # 零售单价快照（分）
    unit_settlement_price: Mapped[int] = mapped_column(Integer, nullable=False)  # 内部结算单价快照（分，赠品为0）
    subtotal_settlement_amount: Mapped[int] = mapped_column(Integer, nullable=False)  # 内部结算小计（分）

    order: Mapped[Order] = relationship("Order", back_populates="items")


class PaymentLog(Base):
    __tablename__ = "payment_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_no: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    direction: Mapped[str] = mapped_column(String(32), nullable=False)  # PREPAY | NOTIFY | QUERY | CLOSE | MOCK
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class NotificationLog(Base):
    __tablename__ = "notification_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="wecom")
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)  # NEW_ORDER | PAY_REVIEW | PAY_REVIEW_OVERDUE | SHIP_REMIND | DAILY | CANCEL_REFUND
    order_no: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # SENT | MOCK_LOGGED | FAILED
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)


class AppLock(Base):
    __tablename__ = "app_locks"

    lock_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    owner_token: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
