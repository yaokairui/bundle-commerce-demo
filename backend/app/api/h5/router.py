from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import RedirectResponse
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_h5_user
from app.config import get_settings
from app.core.cache import get_cache
from app.core.security import create_access_token
from app.core.storage import MAX_PAYMENT_PROOF_BYTES, validate_payment_proof
from app.db import get_db
from app.models.entities import Campaign, Order, Package, PaymentLog, WechatUser
from app.schemas.schemas import (
    AnonymousLoginIn,
    ClaimPaidIn,
    CreateOrderIn,
    CreateOrderOut,
    H5UserProfileOut,
    MockPayConfirmIn,
    OrderH5Out,
    OrderItemH5Out,
    PackageH5Out,
    PackageItemOut,
    PublicConfigOut,
)
from app.services.order_service import (
    AWAITING_PAYMENT,
    OrderError,
    cancel_pending_order,
    claim_order_paid,
    count_bonus_footbath_claimed,
    count_package_sold_seats,
    create_order,
    get_continue_pay_params,
    get_qr_order,
    mark_order_paid,
    order_pay_mode,
    save_qr_pay_proof,
    sync_order_pay_status,
)
from app.services.payment_settings import read_payment_settings
from app.services.stock_service import StockNotEnoughError, compute_package_available_stock
from app.services.wechat_oauth import create_oauth_url, handle_oauth_callback, upsert_wechat_user

router = APIRouter()


def _serialize_order_h5(order: Order) -> OrderH5Out:
    return OrderH5Out(
        order_no=order.order_no,
        status=order.status,
        scene=order.scene,
        total_amount=order.total_amount,
        pay_amount=order.pay_amount,
        sale_id=order.sale_id,
        live_id=order.live_id,
        receiver_name=order.receiver_name,
        receiver_phone=order.receiver_phone,
        receiver_region=order.receiver_region,
        receiver_address=order.receiver_address,
        remark=order.remark,
        bonus_gift_note=order.bonus_gift_note,
        pay_mode=order_pay_mode(order),
        pay_proof_url=order.pay_proof_url,
        pay_claimed_at=order.pay_claimed_at.replace(tzinfo=timezone.utc) if order.pay_claimed_at else None,
        pay_review_note=order.pay_review_note,
        pay_channel=order.pay_channel,
        express_company=order.express_company,
        tracking_no=order.tracking_no,
        paid_at=order.paid_at,
        shipped_at=order.shipped_at,
        created_at=order.created_at,
        items=[
            OrderItemH5Out(
                package_id=i.package_id,
                package_title=i.package_title,
                package_quantity=i.package_quantity,
                product_id=i.product_id,
                product_name=i.product_name,
                product_spec=i.product_spec,
                quantity=i.quantity,
                is_gift=i.is_gift,
                gift_note=i.gift_note,
            )
            for i in order.items
        ],
    )


@router.get("/public/config", response_model=PublicConfigOut)
async def get_public_config(db: AsyncSession = Depends(get_db)) -> PublicConfigOut:
    settings = get_settings()
    payment_settings = await read_payment_settings(db)
    return PublicConfigOut(
        **payment_settings.model_dump(),
        mock_mode=payment_settings.pay_mode == "mock",
        company_name=settings.company_name,
        company_license_info=settings.company_license_info,
        service_phone=settings.service_phone,
        app_domain=settings.app_domain,
    )


@router.post("/h5/auth/anonymous")
async def anonymous_login(payload: AnonymousLoginIn, db: AsyncSession = Depends(get_db)) -> dict:
    # 原始设备 UUID 才是续签凭据。公开 openid 只保存其单向摘要。
    openid = "qr_" + hashlib.sha256(payload.device_id.bytes).hexdigest()
    sale_id = (payload.saleId or "").strip() or None
    if get_settings().effective_pay_mode != "qrcode":
        user = await db.scalar(select(WechatUser).where(WechatUser.openid == openid))
        if user is None:
            raise HTTPException(status_code=404, detail="当前支付方式不支持新的匿名登录")
    else:
        try:
            user = await upsert_wechat_user(db, openid, sale_id)
        except IntegrityError:
            # 同一设备的两个页面首次打开时可能同时创建，复用已写入的账号。
            await db.rollback()
            user = await db.scalar(select(WechatUser).where(WechatUser.openid == openid))
            if user is None:
                raise HTTPException(status_code=503, detail="匿名登录失败，请稍后重试")
        await db.commit()
    token = create_access_token(subject=user.openid, scope="h5", extra={"uid": user.id})
    return {"token": token, "openid": user.openid}


@router.get("/wechat/oauth/url")
async def wechat_oauth_url(
    saleId: str | None = Query(default=None),
    liveId: str | None = Query(default=None),
    path: str = Query(default="/customer-buy"),
    mockOpenid: str = Query(default="mock_openid_001"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if get_settings().effective_pay_mode == "qrcode":
        raise HTTPException(status_code=400, detail="当前使用扫码收款，请使用匿名登录")
    if mockOpenid.startswith("qr_"):
        raise HTTPException(status_code=400, detail="该用户标识不可用于模拟登录")
    return await create_oauth_url(
        session=db,
        sale_id=saleId,
        live_id=liveId,
        redirect_path=path,
        mock_openid=mockOpenid,
    )


@router.get("/wechat/callback")
async def wechat_oauth_callback(
    code: str = Query(...),
    state: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    if get_settings().effective_pay_mode == "qrcode":
        raise HTTPException(status_code=400, detail="当前使用扫码收款，请重新打开商城")
    try:
        target_url = await handle_oauth_callback(db, code=code, state_str=state)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return RedirectResponse(url=target_url, status_code=302)


@router.get("/h5/me", response_model=H5UserProfileOut)
async def get_h5_me(user: WechatUser = Depends(get_current_h5_user)) -> H5UserProfileOut:
    return H5UserProfileOut(
        openid=user.openid,
        first_sale_id=user.first_sale_id,
        last_receiver_name=user.last_receiver_name,
        last_receiver_phone=user.last_receiver_phone,
        last_receiver_region=user.last_receiver_region,
        last_receiver_address=user.last_receiver_address,
    )


@router.get("/h5/packages")
async def list_h5_packages(
    liveId: str | None = Query(default=None),
    scene: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cache = get_cache()
    cache_key = f"packages:public:{liveId or 'default'}:{scene or 'all'}"
    cached = await cache.get(cache_key)
    if cached is not None:
        return cached

    campaign_title = "方寸集物 · 家居选物专场"
    campaign_banner = ""
    camp = None
    if liveId:
        camp = await db.scalar(
            select(Campaign).where(Campaign.live_code == liveId, Campaign.status == "ACTIVE")
        )
    if camp is None:
        camp = await db.scalar(
            select(Campaign)
            .where(Campaign.status == "ACTIVE")
            .order_by(Campaign.id.desc())
            .limit(1)
        )
    if camp:
        campaign_title = camp.title
        campaign_banner = camp.banner_url or ""

    stmt = select(Package).where(Package.status == "ON")
    if scene in ("PRIVATE_FAMILY", "WELLNESS_STORE", "WHOLESALE"):
        stmt = stmt.where(Package.scene == scene)
    pkgs = list((await db.scalars(stmt.order_by(Package.sort_order.asc(), Package.id.asc()))).all())

    out_packages = []
    for p in pkgs:
        sku_stock = compute_package_available_stock(p)
        remaining_seats: int | None = None
        effective_stock = sku_stock
        if p.max_sales_limit is not None:
            sold_seats = await count_package_sold_seats(db, p.id)
            remaining_seats = max(p.max_sales_limit - sold_seats, 0)
            effective_stock = min(sku_stock, remaining_seats)

        reg_count = sum(item.quantity for item in p.items if not item.is_gift)
        gift_count = sum(item.quantity for item in p.items if item.is_gift)

        out_packages.append(
            PackageH5Out(
                id=p.id,
                scene=p.scene,
                title=p.title,
                subtitle=p.subtitle,
                cover_image=p.cover_image,
                detail_html=p.detail_html,
                original_price=p.original_price,
                sale_price=p.sale_price,
                gift_value=p.gift_value,
                max_sales_limit=p.max_sales_limit,
                remaining_seats=remaining_seats,
                available_stock=effective_stock,
                regular_count=reg_count,
                gift_count=gift_count,
                sort_order=p.sort_order,
                items=[
                    PackageItemOut(
                        product_id=item.product_id,
                        sku_code=item.product.sku_code,
                        product_name=item.product.name,
                        product_spec=item.product.spec,
                        quantity=item.quantity,
                        unit_price=item.product.retail_price,
                        is_gift=item.is_gift,
                        gift_note=item.gift_note,
                        image_url=item.product.image_url,
                    )
                    for item in p.items
                    if item.product is not None
                ],
            ).model_dump()
        )

    claimed_bonus = await count_bonus_footbath_claimed(db)
    result = {
        "campaign": {
            "live_id": liveId,
            "title": campaign_title,
            "banner_url": campaign_banner,
            "bonus_footbath_total": 20,
            "bonus_footbath_remaining": max(20 - claimed_bonus, 0),
        },
        "packages": out_packages,
    }
    await cache.set(cache_key, result, ttl=30)
    return result


@router.post("/h5/orders", response_model=CreateOrderOut)
async def create_h5_order(
    payload: CreateOrderIn,
    user: WechatUser = Depends(get_current_h5_user),
    db: AsyncSession = Depends(get_db),
) -> CreateOrderOut:
    try:
        order, pay_params = await create_order(
            session=db,
            user=user,
            package_selections=[(i.package_id, i.quantity) for i in payload.items],
            receiver_name=payload.receiver_name,
            receiver_phone=payload.receiver_phone,
            receiver_region=payload.receiver_region,
            receiver_address=payload.receiver_address,
            remark=payload.remark,
            sale_id=payload.sale_id,
            live_id=payload.live_id,
        )
    except StockNotEnoughError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except OrderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return CreateOrderOut(order=_serialize_order_h5(order), pay_params=pay_params)


@router.get("/h5/orders", response_model=list[OrderH5Out])
async def list_h5_orders(
    status: str | None = Query(default=None),
    user: WechatUser = Depends(get_current_h5_user),
    db: AsyncSession = Depends(get_db),
) -> list[OrderH5Out]:
    stmt = select(Order).where(Order.openid == user.openid)
    if status == "CLOSED":
        stmt = stmt.where(Order.status.in_(["CANCELLED", "REFUNDED"]))
    elif status == "PENDING_PAY":
        stmt = stmt.where(Order.status.in_(AWAITING_PAYMENT))
    elif status == "SHIPPED":
        stmt = stmt.where(Order.status.in_(["SHIPPED", "COMPLETED"]))
    elif status and status != "ALL":
        stmt = stmt.where(Order.status == status)
    stmt = stmt.order_by(Order.id.desc()).limit(100)
    orders = list((await db.scalars(stmt)).all())
    return [_serialize_order_h5(o) for o in orders]


@router.post("/h5/orders/{order_no}/continue-pay")
async def continue_h5_pay(
    order_no: str,
    user: WechatUser = Depends(get_current_h5_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    order = await db.scalar(
        select(Order).where(Order.order_no == order_no, Order.openid == user.openid)
    )
    if order is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    try:
        pay_params = await get_continue_pay_params(db, order)
    except OrderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {"order_no": order.order_no, "pay_params": pay_params}


@router.post("/h5/orders/{order_no}/pay-proof", response_model=OrderH5Out)
async def upload_h5_pay_proof(
    order_no: str,
    request: Request,
    file: UploadFile = File(...),
    user: WechatUser = Depends(get_current_h5_user),
    db: AsyncSession = Depends(get_db),
) -> OrderH5Out:
    try:
        cache = get_cache()
        ip = request.client.host if request.client else "unknown"
        if await cache.increment(f"pay-proof:ip:{ip}", ttl=60) > 60:
            raise OrderError("上传过于频繁，请一分钟后重试", status_code=429)
        if await cache.increment(f"pay-proof:user:{user.openid}", ttl=60) > 12:
            raise OrderError("上传过于频繁，请一分钟后重试", status_code=429)

        order = await get_qr_order(db, order_no, user.openid)
        if order.status not in AWAITING_PAYMENT:
            raise OrderError("当前订单状态不可上传付款截图", status_code=409)
        filename = file.filename or ""
        content = await file.read(MAX_PAYMENT_PROOF_BYTES + 1)
        validate_payment_proof(filename, content)
        order = await save_qr_pay_proof(db, order, filename, content)
    except OrderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=503, detail="读取付款截图失败，请重新上传") from exc
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="截图上传服务暂时不可用，请稍后重试") from exc
    return _serialize_order_h5(order)


@router.post("/h5/orders/{order_no}/claim-paid", response_model=OrderH5Out)
async def claim_h5_paid(
    order_no: str,
    payload: ClaimPaidIn | None = None,
    user: WechatUser = Depends(get_current_h5_user),
    db: AsyncSession = Depends(get_db),
) -> OrderH5Out:
    try:
        order = await claim_order_paid(
            db, order_no, user.openid, payload.pay_channel if payload else None
        )
    except OrderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _serialize_order_h5(order)


@router.post("/h5/orders/{order_no}/cancel")
async def cancel_h5_order(
    order_no: str,
    user: WechatUser = Depends(get_current_h5_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    order = await db.scalar(
        select(Order).where(Order.order_no == order_no, Order.openid == user.openid)
    )
    if order is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    ok = await cancel_pending_order(db, order_no=order_no, reason="客户主动取消")
    if not ok:
        raise HTTPException(status_code=400, detail="当前订单状态不可取消")
    return {"ok": True}


@router.post("/orders/{order_no}/sync-pay-status", response_model=OrderH5Out)
async def sync_h5_order_status(
    order_no: str,
    user: WechatUser = Depends(get_current_h5_user),
    db: AsyncSession = Depends(get_db),
) -> OrderH5Out:
    order = await db.scalar(
        select(Order).where(Order.order_no == order_no, Order.openid == user.openid)
    )
    if order is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    try:
        updated = await sync_order_pay_status(db, order_no)
    except OrderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _serialize_order_h5(updated)


@router.post("/pay/mock/confirm", response_model=OrderH5Out)
async def mock_pay_confirm(
    payload: MockPayConfirmIn,
    user: WechatUser = Depends(get_current_h5_user),
    db: AsyncSession = Depends(get_db),
) -> OrderH5Out:
    """
    模拟微信支付回调确认接口：
    - 非 Mock 模式下严格返回 404，防止生产环境被恶意调用。
    - Mock 模式下走与真实微信回调完全相同的 mark_order_paid 流程。
    """
    settings = get_settings()
    if settings.effective_pay_mode != "mock" or settings.is_production:
        raise HTTPException(status_code=404, detail="支付方式不可用")

    order = await db.scalar(
        select(Order).where(Order.order_no == payload.order_no, Order.openid == user.openid)
    )
    if order is None:
        raise HTTPException(status_code=404, detail="订单不存在")

    if order_pay_mode(order) != "mock":
        raise HTTPException(status_code=400, detail="该订单不支持模拟支付")

    tx_id = f"MOCK_TX_{secrets.token_hex(8).upper()}"
    db.add(
        PaymentLog(
            order_no=order.order_no,
            direction="MOCK",
            payload=f'{{"order_no":"{order.order_no}","transaction_id":"{tx_id}","amount":{order.pay_amount}}}',
            status_code=200,
            note="MOCK_PAY_CONFIRM",
        )
    )
    await db.commit()

    try:
        updated, _ = await mark_order_paid(
            db,
            order_no=order.order_no,
            transaction_id=tx_id,
            amount_fen=order.pay_amount,
            paid_at=datetime.now(timezone.utc),
            expected_mode="mock",
        )
    except OrderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return _serialize_order_h5(updated)
