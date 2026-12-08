from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin, require_full_admin
from app.config import get_settings
from app.core.cache import get_cache
from app.core.security import create_access_token, hash_password, verify_password
from app.core.storage import get_storage
from app.db import get_db
from app.models.entities import (
    AdminUser,
    Campaign,
    NotificationLog,
    Order,
    Package,
    PackageItem,
    Product,
    SalesRep,
)
from app.schemas.schemas import (
    AdminChangePasswordIn,
    AdminLoginIn,
    AdminLoginOut,
    AdminUserOut,
    CampaignIn,
    ConfirmPaidIn,
    PackageIn,
    PaymentSettingsIn,
    PaymentSettingsOut,
    ProductAdminOut,
    ProductIn,
    ReasonIn,
    SalesRepIn,
    ShipOrderIn,
)
from app.services.excel_service import export_pending_ship_excel, import_tracking_excel
from app.services.order_service import (
    OrderError,
    cancel_pending_order,
    confirm_qr_payment,
    mark_order_refunded,
    order_pay_mode,
    reject_qr_payment,
    ship_order,
)
from app.services.payment_settings import read_payment_settings, write_payment_settings
from app.services.stock_service import compute_package_available_stock

router = APIRouter(prefix="/admin")


def _serialize_order_admin(order: Order, role: str) -> dict:
    is_admin = role == "admin"
    data = {
        "id": order.id,
        "order_no": order.order_no,
        "openid": order.openid,
        "sale_id": order.sale_id,
        "live_id": order.live_id,
        "total_amount": order.total_amount,
        "pay_amount": order.pay_amount,
        "status": order.status,
        "transaction_id": order.transaction_id,
        "paid_at": order.paid_at,
        "receiver_name": order.receiver_name,
        "receiver_phone": order.receiver_phone,
        "receiver_region": order.receiver_region,
        "receiver_address": order.receiver_address,
        "remark": order.remark,
        "scene": order.scene,
        "bonus_gift_note": order.bonus_gift_note,
        "express_company": order.express_company,
        "tracking_no": order.tracking_no,
        "shipped_at": order.shipped_at,
        "completed_at": order.completed_at,
        "cancel_reason": order.cancel_reason,
        "refund_reason": order.refund_reason,
        "created_at": order.created_at,
        "items": [],
    }
    if is_admin:
        data.update(
            total_settlement_amount=order.total_settlement_amount,
            pay_mode=order_pay_mode(order),
            pay_proof_url=order.pay_proof_url,
            pay_claimed_at=order.pay_claimed_at.replace(tzinfo=timezone.utc) if order.pay_claimed_at else None,
            pay_review_note=order.pay_review_note,
            pay_channel=order.pay_channel,
        )

    for i in order.items:
        item_dict = {
            "id": i.id,
            "package_id": i.package_id,
            "package_title": i.package_title,
            "package_quantity": i.package_quantity,
            "product_id": i.product_id,
            "product_name": i.product_name,
            "product_spec": i.product_spec,
            "quantity": i.quantity,
            "is_gift": i.is_gift,
            "gift_note": i.gift_note,
            "unit_retail_price": i.unit_retail_price,
        }
        if is_admin:
            item_dict["unit_settlement_price"] = i.unit_settlement_price
            item_dict["subtotal_settlement_amount"] = i.subtotal_settlement_amount
        data["items"].append(item_dict)

    return data


# ---------- 认证 ----------

@router.post("/auth/login", response_model=AdminLoginOut)
async def admin_login(payload: AdminLoginIn, db: AsyncSession = Depends(get_db)) -> AdminLoginOut:
    admin = await db.scalar(
        select(AdminUser).where(AdminUser.username == payload.username, AdminUser.is_active.is_(True))
    )
    if admin is None or not verify_password(payload.password, admin.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    token = create_access_token(
        subject=admin.username,
        scope="admin",
        extra={"role": admin.role, "uid": admin.id},
    )
    return AdminLoginOut(
        token=token,
        user=AdminUserOut(
            id=admin.id,
            username=admin.username,
            display_name=admin.display_name,
            role=admin.role,
        ),
    )


@router.get("/auth/me", response_model=AdminUserOut)
async def admin_me(admin: AdminUser = Depends(get_current_admin)) -> AdminUserOut:
    return AdminUserOut(
        id=admin.id,
        username=admin.username,
        display_name=admin.display_name,
        role=admin.role,
    )


@router.post("/auth/change-password")
async def admin_change_password(
    payload: AdminChangePasswordIn,
    admin: AdminUser = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not verify_password(payload.old_password, admin.password_hash):
        raise HTTPException(status_code=400, detail="原密码不正确")
    admin.password_hash = hash_password(payload.new_password)
    await db.commit()
    return {"ok": True}


# ---------- 首页看板 ----------

@router.get("/dashboard")
async def admin_dashboard(
    admin: AdminUser = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    settings = get_settings()
    tz_cn = timezone(timedelta(hours=8))
    today_start_utc = datetime.now(tz_cn).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)

    valid_statuses = ["PAID", "SHIPPED", "COMPLETED"]
    today_row = (
        await db.execute(
            select(func.count(Order.id), func.coalesce(func.sum(Order.pay_amount), 0)).where(
                Order.status.in_(valid_statuses),
                Order.paid_at >= today_start_utc,
            )
        )
    ).one()

    pending_ship_count = int(
        (await db.scalar(select(func.count(Order.id)).where(Order.status == "PAID"))) or 0
    )

    first_hours = settings.ship_remind_hour_levels[0] if settings.ship_remind_hour_levels else 4
    overdue_cutoff = datetime.now(timezone.utc) - timedelta(hours=first_hours)
    overdue_orders = list(
        (
            await db.scalars(
                select(Order)
                .where(Order.status == "PAID", Order.paid_at <= overdue_cutoff)
                .order_by(Order.paid_at.asc())
                .limit(20)
            )
        ).all()
    )

    pending_review_count = None
    if admin.role == "admin":
        pending_review_count = await db.scalar(
            select(func.count(Order.id)).where(Order.status == "PAY_REVIEW")
        )

    return {
        "pending_review_count": int(pending_review_count or 0),
        "today_order_count": int(today_row[0] or 0),
        "today_gmv_fen": int(today_row[1] or 0),
        "pending_ship_count": pending_ship_count,
        "overdue_threshold_hours": first_hours,
        "overdue_orders": [_serialize_order_admin(o, admin.role) for o in overdue_orders],
    }


# ---------- 单品管理（仅 admin） ----------

@router.get("/products", response_model=list[ProductAdminOut])
async def list_products(
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> list[ProductAdminOut]:
    rows = list((await db.scalars(select(Product).order_by(Product.id.desc()))).all())
    return [
        ProductAdminOut(
            id=p.id,
            sku_code=p.sku_code,
            name=p.name,
            spec=p.spec,
            retail_price=p.retail_price,
            internal_settlement_price=p.internal_settlement_price,
            stock=p.stock,
            image_url=p.image_url,
            status=p.status,
            created_at=p.created_at,
        )
        for p in rows
    ]


@router.post("/products", response_model=ProductAdminOut)
async def create_product(
    payload: ProductIn,
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> ProductAdminOut:
    exists = await db.scalar(select(Product).where(Product.sku_code == payload.sku_code))
    if exists:
        raise HTTPException(status_code=400, detail="SKU 编码已存在")
    prod = Product(**payload.model_dump())
    db.add(prod)
    await db.commit()
    await db.refresh(prod)
    await get_cache().delete_prefix("packages:")
    return ProductAdminOut.model_validate(prod, from_attributes=True)


@router.put("/products/{product_id}", response_model=ProductAdminOut)
async def update_product(
    product_id: int,
    payload: ProductIn,
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> ProductAdminOut:
    prod = await db.get(Product, product_id)
    if prod is None:
        raise HTTPException(status_code=404, detail="单品不存在")
    for k, v in payload.model_dump().items():
        setattr(prod, k, v)
    await db.commit()
    await db.refresh(prod)
    await get_cache().delete_prefix("packages:")
    return ProductAdminOut.model_validate(prod, from_attributes=True)


# ---------- 套餐管理（仅 admin） ----------

def _serialize_package_admin(pkg: Package) -> dict:
    settlement_cost = sum(
        (i.product.internal_settlement_price * i.quantity)
        for i in pkg.items
        if i.product is not None and not i.is_gift
    )
    gift_cost = sum(
        (i.product.internal_settlement_price * i.quantity)
        for i in pkg.items
        if i.product is not None and i.is_gift
    )
    return {
        "id": pkg.id,
        "scene": pkg.scene,
        "title": pkg.title,
        "subtitle": pkg.subtitle,
        "cover_image": pkg.cover_image,
        "detail_html": pkg.detail_html,
        "original_price": pkg.original_price,
        "sale_price": pkg.sale_price,
        "gift_value": pkg.gift_value or gift_cost,
        "max_sales_limit": pkg.max_sales_limit,
        "campaign_id": pkg.campaign_id,
        "sort_order": pkg.sort_order,
        "status": pkg.status,
        "available_stock": compute_package_available_stock(pkg),
        "internal_settlement_cost": settlement_cost,
        "gift_cost": gift_cost,
        "items": [
            {
                "product_id": i.product_id,
                "product_name": i.product.name if i.product else "",
                "product_spec": i.product.spec if i.product else "",
                "quantity": i.quantity,
                "is_gift": i.is_gift,
                "gift_note": i.gift_note,
                "unit_settlement_price": i.product.internal_settlement_price if i.product else 0,
                "product_stock": i.product.stock if i.product else 0,
            }
            for i in pkg.items
        ],
    }


@router.get("/packages")
async def list_admin_packages(
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    pkgs = list(
        (await db.scalars(select(Package).order_by(Package.sort_order.asc(), Package.id.desc()))).all()
    )
    return [_serialize_package_admin(p) for p in pkgs]


@router.post("/packages")
async def create_package(
    payload: PackageIn,
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    pkg = Package(
        scene=payload.scene,
        title=payload.title,
        subtitle=payload.subtitle,
        cover_image=payload.cover_image,
        detail_html=payload.detail_html,
        original_price=payload.original_price,
        sale_price=payload.sale_price,
        gift_value=payload.gift_value,
        max_sales_limit=payload.max_sales_limit,
        campaign_id=payload.campaign_id,
        sort_order=payload.sort_order,
        status=payload.status,
    )
    db.add(pkg)
    await db.flush()
    for item in payload.items:
        prod = await db.get(Product, item.product_id)
        if prod is None:
            raise HTTPException(status_code=400, detail=f"单品 ID {item.product_id} 不存在")
        db.add(
            PackageItem(
                package_id=pkg.id,
                product_id=item.product_id,
                quantity=item.quantity,
                is_gift=item.is_gift,
                gift_note=item.gift_note,
            )
        )
    await db.commit()
    await db.refresh(pkg)
    await get_cache().delete_prefix("packages:")
    return _serialize_package_admin(pkg)


@router.put("/packages/{package_id}")
async def update_package(
    package_id: int,
    payload: PackageIn,
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    pkg = await db.get(Package, package_id)
    if pkg is None:
        raise HTTPException(status_code=404, detail="套餐不存在")

    pkg.scene = payload.scene
    pkg.title = payload.title
    pkg.subtitle = payload.subtitle
    pkg.cover_image = payload.cover_image
    pkg.detail_html = payload.detail_html
    pkg.original_price = payload.original_price
    pkg.sale_price = payload.sale_price
    pkg.gift_value = payload.gift_value
    pkg.max_sales_limit = payload.max_sales_limit
    pkg.campaign_id = payload.campaign_id
    pkg.sort_order = payload.sort_order
    pkg.status = payload.status

    pkg.items.clear()
    await db.flush()
    for item in payload.items:
        prod = await db.get(Product, item.product_id)
        if prod is None:
            raise HTTPException(status_code=400, detail=f"单品 ID {item.product_id} 不存在")
        pkg.items.append(
            PackageItem(
                product_id=item.product_id,
                quantity=item.quantity,
                is_gift=item.is_gift,
                gift_note=item.gift_note,
            )
        )

    await db.commit()
    await db.refresh(pkg)
    await get_cache().delete_prefix("packages:")
    return _serialize_package_admin(pkg)


# ---------- 销售员与活动（仅 admin） ----------

@router.get("/sales-reps")
async def list_sales_reps(
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = list((await db.scalars(select(SalesRep).order_by(SalesRep.id.desc()))).all())
    return [
        {
            "id": r.id,
            "sale_code": r.sale_code,
            "name": r.name,
            "phone": r.phone,
            "department": r.department,
            "status": r.status,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/sales-reps")
async def create_sales_rep(
    payload: SalesRepIn,
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    sale_code = (payload.sale_code or "").strip() or f"S{secrets.token_hex(3).upper()}"
    exists = await db.scalar(select(SalesRep).where(SalesRep.sale_code == sale_code))
    if exists:
        raise HTTPException(status_code=400, detail="销售编码已存在")
    rep = SalesRep(
        sale_code=sale_code,
        name=payload.name,
        phone=payload.phone,
        department=payload.department,
        status=payload.status,
    )
    db.add(rep)
    await db.commit()
    await db.refresh(rep)
    return {"id": rep.id, "sale_code": rep.sale_code, "name": rep.name, "status": rep.status}


@router.put("/sales-reps/{rep_id}")
async def update_sales_rep(
    rep_id: int,
    payload: SalesRepIn,
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rep = await db.get(SalesRep, rep_id)
    if rep is None:
        raise HTTPException(status_code=404, detail="销售员不存在")
    rep.name = payload.name
    rep.phone = payload.phone
    rep.department = payload.department
    rep.status = payload.status
    await db.commit()
    return {"id": rep.id, "sale_code": rep.sale_code, "name": rep.name, "status": rep.status}


@router.get("/campaigns")
async def list_campaigns(
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = list((await db.scalars(select(Campaign).order_by(Campaign.id.desc()))).all())
    return [
        {
            "id": c.id,
            "live_code": c.live_code,
            "title": c.title,
            "banner_url": c.banner_url,
            "status": c.status,
            "created_at": c.created_at,
        }
        for c in rows
    ]


@router.post("/campaigns")
async def create_campaign(
    payload: CampaignIn,
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    live_code = (payload.live_code or "").strip() or f"L{secrets.token_hex(3).upper()}"
    exists = await db.scalar(select(Campaign).where(Campaign.live_code == live_code))
    if exists:
        raise HTTPException(status_code=400, detail="活动编码已存在")
    camp = Campaign(
        live_code=live_code,
        title=payload.title,
        banner_url=payload.banner_url,
        status=payload.status,
    )
    db.add(camp)
    await db.commit()
    await db.refresh(camp)
    await get_cache().delete_prefix("packages:")
    return {
        "id": camp.id,
        "live_code": camp.live_code,
        "title": camp.title,
        "banner_url": camp.banner_url,
        "status": camp.status,
    }


@router.put("/campaigns/{campaign_id}")
async def update_campaign(
    campaign_id: int,
    payload: CampaignIn,
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    camp = await db.get(Campaign, campaign_id)
    if camp is None:
        raise HTTPException(status_code=404, detail="活动场次不存在")
    camp.title = payload.title
    camp.banner_url = payload.banner_url
    camp.status = payload.status
    await db.commit()
    await db.refresh(camp)
    await get_cache().delete_prefix("packages:")
    return {
        "id": camp.id,
        "live_code": camp.live_code,
        "title": camp.title,
        "banner_url": camp.banner_url,
        "status": camp.status,
    }


# ---------- 订单与发货（admin + shipper，字段按角色过滤） ----------

@router.get("/orders")
async def list_admin_orders(
    order_no: str | None = Query(default=None),
    status: str | None = Query(default=None),
    phone: str | None = Query(default=None),
    sale_id: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    admin: AdminUser = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    stmt = select(Order)
    if admin.role == "shipper":
        # 发货员仅看待发货、已发货、已完成订单
        stmt = stmt.where(Order.status.in_(["PAID", "SHIPPED", "COMPLETED"]))
    if order_no:
        stmt = stmt.where(Order.order_no.contains(order_no.strip()))
    if status and status != "ALL":
        stmt = stmt.where(Order.status == status)
    if phone:
        stmt = stmt.where(Order.receiver_phone.contains(phone.strip()))
    if sale_id:
        stmt = stmt.where(Order.sale_id == sale_id.strip())
    if date_from:
        try:
            dt_from = datetime.fromisoformat(date_from).replace(tzinfo=timezone.utc)
            stmt = stmt.where(Order.created_at >= dt_from)
        except ValueError:
            pass
    if date_to:
        try:
            dt_to = datetime.fromisoformat(date_to).replace(tzinfo=timezone.utc) + timedelta(days=1)
            stmt = stmt.where(Order.created_at < dt_to)
        except ValueError:
            pass

    total = int((await db.scalar(select(func.count()).select_from(stmt.subquery()))) or 0)
    orders = list(
        (
            await db.scalars(
                stmt.order_by(Order.id.desc()).offset((page - 1) * page_size).limit(page_size)
            )
        ).all()
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_serialize_order_admin(o, admin.role) for o in orders],
    }


@router.get("/orders/{order_no}")
async def get_admin_order_detail(
    order_no: str,
    admin: AdminUser = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    order = await db.scalar(select(Order).where(Order.order_no == order_no))
    if order is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    if admin.role == "shipper" and order.status not in ("PAID", "SHIPPED", "COMPLETED"):
        raise HTTPException(status_code=403, detail="无权查看该状态订单")
    return _serialize_order_admin(order, admin.role)


@router.post("/orders/{order_no}/ship")
async def admin_ship_order(
    order_no: str,
    payload: ShipOrderIn,
    admin: AdminUser = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        order = await ship_order(db, order_no, payload.express_company, payload.tracking_no)
    except OrderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _serialize_order_admin(order, admin.role)


@router.post("/orders/{order_no}/confirm-paid")
async def admin_confirm_paid(
    order_no: str,
    payload: ConfirmPaidIn | None = None,
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        order = await confirm_qr_payment(db, order_no, payload.transaction_id if payload else None)
    except OrderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _serialize_order_admin(order, "admin")


@router.post("/orders/{order_no}/reject-paid")
async def admin_reject_paid(
    order_no: str,
    payload: ReasonIn,
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        order = await reject_qr_payment(db, order_no, payload.reason)
    except OrderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _serialize_order_admin(order, admin.role)


@router.post("/orders/{order_no}/cancel")
async def admin_cancel_order(
    order_no: str,
    payload: ReasonIn,
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    ok = await cancel_pending_order(
        db, order_no=order_no, reason=payload.reason, close_remote=True,
        notify_wecom=True, allow_review=True,
    )
    if not ok:
        raise HTTPException(status_code=400, detail="仅待支付或待核收订单可取消")
    return {"ok": True}


@router.post("/orders/{order_no}/refund")
async def admin_refund_order(
    order_no: str,
    payload: ReasonIn,
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        order = await mark_order_refunded(db, order_no, payload.reason)
    except OrderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _serialize_order_admin(order, admin.role)


@router.get("/orders/export/pending-ship")
async def export_pending_ship(
    admin: AdminUser = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> Response:
    orders = list(
        (
            await db.scalars(
                select(Order).where(Order.status == "PAID").order_by(Order.paid_at.asc())
            )
        ).all()
    )
    content = export_pending_ship_excel(orders)
    filename = f"pending_ship_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/orders/import/tracking")
async def import_tracking(
    file: UploadFile = File(...),
    admin: AdminUser = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="请上传 .xlsx 格式 Excel 文件")
    content = await file.read()
    return await import_tracking_excel(db, content)


# ---------- 系统设置（仅 admin） ----------

@router.get("/settings", response_model=PaymentSettingsOut)
async def get_admin_payment_settings(
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> PaymentSettingsOut:
    return await read_payment_settings(db)


@router.put("/settings", response_model=PaymentSettingsOut)
async def update_admin_payment_settings(
    payload: PaymentSettingsIn,
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> PaymentSettingsOut:
    try:
        return await write_payment_settings(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------- 上传与日志（仅 admin） ----------

@router.post("/uploads/image")
async def upload_image(
    file: UploadFile = File(...),
    admin: AdminUser = Depends(require_full_admin),
) -> dict:
    content = await file.read()
    try:
        url = await get_storage().save_image(file.filename or "image.png", content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"url": url}


@router.get("/notifications")
async def list_notifications(
    admin: AdminUser = Depends(require_full_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    logs = list(
        (
            await db.scalars(select(NotificationLog).order_by(NotificationLog.id.desc()).limit(50))
        ).all()
    )
    return [
        {
            "id": l.id,
            "channel": l.channel,
            "event_type": l.event_type,
            "order_no": l.order_no,
            "content": l.content,
            "status": l.status,
            "attempts": l.attempts,
            "error_message": l.error_message,
            "created_at": l.created_at,
        }
        for l in logs
    ]
