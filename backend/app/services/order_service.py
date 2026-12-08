from __future__ import annotations

import hashlib
import json
import secrets
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import PayMode, get_settings
from app.core.cache import get_cache
from app.core.storage import get_storage
from app.models.entities import (
    Order,
    OrderItem,
    Package,
    PaymentLog,
    SalesRep,
    WechatUser,
)
from app.services.notify.wecom import (
    build_cancel_refund_markdown,
    build_new_order_markdown,
    build_pay_review_markdown,
    fire_and_forget_wecom,
)
from app.services.pay import get_pay_provider
from app.services.pay.base import PayProvider
from app.services.stock_service import release_order_stock, reserve_sku_stock


class OrderError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        self.message = message
        self.status_code = status_code
        super().__init__(message)


AWAITING_PAYMENT = ("PENDING_PAY", "PAY_REVIEW")
PAID_STATUSES = ("PAID", "SHIPPED", "COMPLETED", "REFUNDED")


def order_pay_mode(order: Order) -> PayMode:
    if order.pay_mode in ("qrcode", "mock", "wechat_v3"):
        return order.pay_mode
    if (order.prepay_id or "").startswith("mock_prepay_"):
        return "mock"
    return "wechat_v3"


def pending_since():
    # 驳回后重新计算支付时间，给客户留出完整的重试窗口。
    return case(
        (Order.pay_review_note.is_not(None), Order.updated_at),
        else_=Order.created_at,
    )


async def _sale_name(session: AsyncSession, sale_id: str | None) -> str | None:
    if sale_id:
        return await session.scalar(select(SalesRep.name).where(SalesRep.sale_code == sale_id))
    return None


def generate_order_no() -> str:
    now = datetime.now(timezone.utc) + timedelta(hours=8)
    return f"DEMO{now.strftime('%Y%m%d%H%M%S')}{secrets.randbelow(900000) + 100000}"


async def count_package_sold_seats(session: AsyncSession, package_id: int) -> int:
    """统计某限购套餐在有效订单（待支付/已支付/已发货/已完成）中已占用的席位数。"""
    sub = (
        select(OrderItem.order_id, func.max(OrderItem.package_quantity).label("pkg_qty"))
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            OrderItem.package_id == package_id,
            Order.status.in_([*AWAITING_PAYMENT, "PAID", "SHIPPED", "COMPLETED"]),
        )
        .group_by(OrderItem.order_id)
        .subquery()
    )
    total = await session.scalar(select(func.coalesce(func.sum(sub.c.pkg_qty), 0)))
    return int(total or 0)


async def count_bonus_footbath_claimed(session: AsyncSession) -> int:
    """统计已获得「前20名满270加赠软木杯垫」彩蛋的有效付款订单数。"""
    cnt = await session.scalar(
        select(func.count(Order.id)).where(
            Order.status.in_(["PAID", "SHIPPED", "COMPLETED"]),
            Order.bonus_gift_note.is_not(None),
        )
    )
    return int(cnt or 0)


def _build_fingerprint(
    openid: str,
    items: list[tuple[int, int]],
    receiver_phone: str,
    receiver_address: str,
) -> str:
    canonical = json.dumps(
        {
            "openid": openid,
            "items": sorted(items),
            "phone": receiver_phone.strip(),
            "addr": receiver_address.strip(),
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


async def create_order(
    session: AsyncSession,
    user: WechatUser,
    package_selections: list[tuple[int, int]],
    receiver_name: str,
    receiver_phone: str,
    receiver_region: str,
    receiver_address: str,
    remark: str | None = None,
    sale_id: str | None = None,
    live_id: str | None = None,
    pay_provider: PayProvider | None = None,
) -> tuple[Order, dict[str, Any]]:
    """
    创建订单：
    1. 10 秒防重复提交
    2. 后端严格校验套餐状态与真实价格（忽略前端任何金额）
    3. 事务内预扣 SKU 库存（防超卖）
    4. 写入主订单与 SKU 价格快照（零售价 + 内部供货结算价）
    5. 记忆用户最近收货地址 & 绑定首次销售归属
    6. 调用支付提供方获取 JSAPI 调起参数
    """
    if not package_selections:
        raise OrderError("请至少选择一个套餐")

    provider = pay_provider or get_pay_provider()
    if provider.mode != "qrcode" and user.openid.startswith("qr_"):
        raise OrderError("请通过微信登录后下单", status_code=401)

    merged_pkgs: dict[int, int] = defaultdict(int)
    for pkg_id, qty in package_selections:
        if qty <= 0 or qty > 99:
            raise OrderError("单个套餐购买数量需在 1~99 之间")
        merged_pkgs[pkg_id] += qty

    fingerprint = _build_fingerprint(
        user.openid,
        list(merged_pkgs.items()),
        receiver_phone,
        receiver_address,
    )
    ten_sec_ago = datetime.now(timezone.utc) - timedelta(seconds=10)
    dup_order = await session.scalar(
        select(Order)
        .where(
            Order.openid == user.openid,
            Order.submit_fingerprint == fingerprint,
            Order.status == "PENDING_PAY",
            Order.created_at >= ten_sec_ago,
        )
        .order_by(Order.id.desc())
        .limit(1)
    )
    if dup_order is not None and order_pay_mode(dup_order) == provider.mode:
        prepay = await provider.create_jsapi_prepay(
            order_no=dup_order.order_no,
            description=dup_order.items[0].package_title if dup_order.items else "方寸集物套餐",
            amount_fen=dup_order.pay_amount,
            openid=user.openid,
        )
        return dup_order, prepay.jsapi_params

    pkg_ids = sorted(merged_pkgs.keys())
    packages = list(
        (await session.scalars(select(Package).where(Package.id.in_(pkg_ids)))).all()
    )
    pkg_map = {p.id: p for p in packages}
    if len(pkg_map) != len(pkg_ids):
        raise OrderError("所选套餐不存在或已删除")

    total_amount = 0
    total_settlement_amount = 0
    sku_need: dict[int, int] = defaultdict(int)
    sku_names: dict[int, str] = {}
    order_items_to_create: list[OrderItem] = []
    primary_scene: str | None = None

    for pkg_id in pkg_ids:
        pkg = pkg_map[pkg_id]
        pkg_qty = merged_pkgs[pkg_id]
        if pkg.status != "ON":
            raise OrderError(f"套餐「{pkg.title}」已下架")
        if not pkg.items:
            raise OrderError(f"套餐「{pkg.title}」未配置商品明细")

        if primary_scene is None:
            primary_scene = pkg.scene

        # 限售席位校验（如 ¥1,569 档全网限量 3 席）
        if pkg.max_sales_limit is not None:
            sold_seats = await count_package_sold_seats(session, pkg.id)
            remaining_seats = max(pkg.max_sales_limit - sold_seats, 0)
            if pkg_qty > remaining_seats:
                raise OrderError(
                    f"套餐「{pkg.title}」限量 {pkg.max_sales_limit} 席，当前仅剩 {remaining_seats} 席"
                )

        total_amount += pkg.sale_price * pkg_qty
        for pi in pkg.items:
            prod = pi.product
            if prod is None or prod.status != "ON":
                raise OrderError(f"套餐「{pkg.title}」包含已下架商品，暂时无法下单")
            sku_qty = pi.quantity * pkg_qty
            sku_need[prod.id] += sku_qty
            sku_names[prod.id] = prod.name

            # 正装区原价实收计入内部结算，赠品区按 ¥0 结算但同样预扣真实库存
            unit_settlement = 0 if pi.is_gift else prod.internal_settlement_price
            subtotal_settlement = unit_settlement * sku_qty
            total_settlement_amount += subtotal_settlement
            order_items_to_create.append(
                OrderItem(
                    package_id=pkg.id,
                    package_title=pkg.title,
                    package_quantity=pkg_qty,
                    product_id=prod.id,
                    product_name=prod.name,
                    product_spec=prod.spec,
                    quantity=sku_qty,
                    is_gift=pi.is_gift,
                    gift_note=pi.gift_note,
                    unit_retail_price=prod.retail_price,
                    unit_settlement_price=unit_settlement,
                    subtotal_settlement_amount=subtotal_settlement,
                )
            )

    if total_amount <= 0:
        raise OrderError("订单金额异常")

    # 预扣库存（条件更新防超卖）
    await reserve_sku_stock(session, sku_need, sku_names)

    # 销售归属：本次链接优先，否则使用首次绑定
    effective_sale_id = (sale_id or "").strip() or user.first_sale_id
    if not user.first_sale_id and effective_sale_id:
        user.first_sale_id = effective_sale_id

    # 记忆上次收货信息
    user.last_receiver_name = receiver_name.strip()
    user.last_receiver_phone = receiver_phone.strip()
    user.last_receiver_region = receiver_region.strip()
    user.last_receiver_address = receiver_address.strip()

    order_no = generate_order_no()
    order = Order(
        order_no=order_no,
        user_id=user.id,
        openid=user.openid,
        sale_id=effective_sale_id,
        live_id=(live_id or "").strip() or None,
        total_amount=total_amount,
        pay_amount=total_amount,
        total_settlement_amount=total_settlement_amount,
        status="PENDING_PAY",
        pay_mode=provider.mode,
        receiver_name=receiver_name.strip(),
        receiver_phone=receiver_phone.strip(),
        receiver_region=receiver_region.strip(),
        receiver_address=receiver_address.strip(),
        remark=(remark or "").strip() or None,
        scene=primary_scene,
        submit_fingerprint=fingerprint,
    )
    order.items = order_items_to_create
    session.add(order)
    await session.flush()

    # 调起预下单
    first_title = pkg_map[pkg_ids[0]].title
    desc = f"{first_title}等" if len(pkg_ids) > 1 else first_title
    try:
        prepay = await provider.create_jsapi_prepay(
            order_no=order.order_no,
            description=desc,
            amount_fen=order.pay_amount,
            openid=user.openid,
        )
    except Exception as exc:
        await session.rollback()
        raise OrderError(f"发起支付失败：{exc}", status_code=502) from exc

    order.prepay_id = prepay.prepay_id
    session.add(
        PaymentLog(
            order_no=order.order_no,
            direction="PREPAY" if prepay.mode != "mock" else "MOCK",
            payload=json.dumps({"prepay_id": prepay.prepay_id, "amount_fen": order.pay_amount}, ensure_ascii=False),
            status_code=200,
        )
    )
    await session.commit()
    await get_cache().delete_prefix("packages:")
    await session.refresh(order)
    return order, prepay.jsapi_params


async def get_continue_pay_params(
    session: AsyncSession,
    order: Order,
    pay_provider: PayProvider | None = None,
) -> dict[str, Any]:
    if order.status != "PENDING_PAY":
        raise OrderError("当前订单状态不可支付")
    mode = order_pay_mode(order)
    if mode == "mock" and get_settings().effective_pay_mode != "mock":
        raise OrderError("当前模式无法继续支付模拟订单")
    provider = pay_provider or get_pay_provider(mode)
    first_title = order.items[0].package_title if order.items else "方寸集物套餐"
    try:
        prepay = await provider.create_jsapi_prepay(
            order_no=order.order_no,
            description=first_title,
            amount_fen=order.pay_amount,
            openid=order.openid,
        )
    except Exception as exc:
        raise OrderError("发起支付失败，请稍后重试", status_code=502) from exc
    order.prepay_id = prepay.prepay_id
    await session.commit()
    return prepay.jsapi_params


async def mark_order_paid(
    session: AsyncSession,
    order_no: str,
    transaction_id: str,
    amount_fen: int,
    paid_at: datetime | None = None,
    notify_async: bool = True,
    expected_mode: PayMode | None = None,
) -> tuple[Order, bool]:
    """
    将订单标记为已支付（严格幂等）：
    - 通过待支付或待核收状态的条件更新，确保重复通知只处理一次。
    - 校验实付金额与订单金额一致。
    - 返回 (order, transitioned_now)。
    """
    order = await session.scalar(select(Order).where(Order.order_no == order_no))
    if order is None:
        raise OrderError(f"订单不存在：{order_no}", status_code=404)

    if expected_mode and order_pay_mode(order) != expected_mode:
        raise OrderError("订单支付方式不匹配")

    if amount_fen != order.pay_amount:
        session.add(
            PaymentLog(
                order_no=order_no,
                direction="NOTIFY",
                payload=json.dumps(
                    {"expected": order.pay_amount, "actual": amount_fen, "transaction_id": transaction_id}
                ),
                status_code=400,
                note="AMOUNT_MISMATCH",
            )
        )
        await session.commit()
        raise OrderError(f"支付金额不一致：期望 {order.pay_amount}，实付 {amount_fen}", status_code=400)

    if order.status not in AWAITING_PAYMENT:
        # 幂等：已处理过，直接返回
        return order, False

    now = paid_at or datetime.now(timezone.utc)

    # 专场加赠：居家选物 / 线下门店满 ¥270 及以上前 20 名付款客户，额外加赠 1 组软木杯垫
    bonus_note: str | None = None
    if order.scene in ("PRIVATE_FAMILY", "WELLNESS_STORE") and order.pay_amount >= 27000:
        claimed = await count_bonus_footbath_claimed(session)
        if claimed < 20:
            bonus_note = f"前20名满270彩蛋（第{claimed + 1}/20名）：额外加赠软木杯垫×1组"

    result = await session.execute(
        update(Order)
        .where(Order.id == order.id, Order.status.in_(AWAITING_PAYMENT))
        .values(
            status="PAID",
            pay_review_note=None,
            transaction_id=transaction_id,
            paid_at=now,
            bonus_gift_note=bonus_note,
            updated_at=datetime.now(timezone.utc),
        )
    )
    if result.rowcount == 0:
        await session.rollback()
        refreshed = await session.scalar(select(Order).where(Order.order_no == order_no))
        return refreshed or order, False

    await session.commit()
    await session.refresh(order)

    msg = build_new_order_markdown(order, sale_name=await _sale_name(session, order.sale_id))
    if notify_async:
        fire_and_forget_wecom("NEW_ORDER", msg, order_no=order.order_no)
    else:
        from app.services.notify.wecom import send_wecom_markdown

        await send_wecom_markdown("NEW_ORDER", msg, order_no=order.order_no, session=session)
        await session.commit()

    return order, True


async def get_qr_order(
    session: AsyncSession, order_no: str, openid: str | None = None
) -> Order:
    query = select(Order).where(Order.order_no == order_no)
    if openid is not None:
        query = query.where(Order.openid == openid)
    order = await session.scalar(query)
    if order is None:
        raise OrderError("订单不存在", status_code=404)
    if order_pay_mode(order) != "qrcode":
        raise OrderError("该订单不支持扫码收款操作")
    return order


async def claim_order_paid(
    session: AsyncSession, order_no: str, openid: str, pay_channel: str | None
) -> Order:
    order = await get_qr_order(session, order_no, openid)
    if order.status == "PAY_REVIEW":
        return order
    now = datetime.now(timezone.utc)
    updated = await session.execute(
        update(Order)
        .where(Order.id == order.id, Order.status == "PENDING_PAY")
        .values(
            status="PAY_REVIEW",
            pay_claimed_at=now,
            pay_channel=pay_channel,
            pay_review_note=None,
            pay_review_reminded=False,
        )
    )
    if updated.rowcount == 0:
        await session.rollback()
        order = await get_qr_order(session, order_no, openid)
        if order.status == "PAY_REVIEW":
            return order
        raise OrderError("当前订单状态不可提交付款声明", status_code=409)

    await session.commit()
    await session.refresh(order)
    msg = build_pay_review_markdown(order, sale_name=await _sale_name(session, order.sale_id))
    fire_and_forget_wecom("PAY_REVIEW", msg, order_no=order_no)
    return order


async def confirm_qr_payment(
    session: AsyncSession, order_no: str, transaction_id: str | None
) -> Order:
    order = await get_qr_order(session, order_no)
    if order.status not in (*AWAITING_PAYMENT, *PAID_STATUSES):
        raise OrderError("当前订单状态不可确认到账", status_code=409)
    order, _ = await mark_order_paid(
        session,
        order_no=order_no,
        transaction_id=(transaction_id or "").strip() or f"QR_{order_no}",
        amount_fen=order.pay_amount,
        expected_mode="qrcode",
    )
    if order.status not in PAID_STATUSES:
        raise OrderError("订单状态已变化，请刷新后重试", status_code=409)
    return order


async def reject_qr_payment(session: AsyncSession, order_no: str, reason: str) -> Order:
    if not reason.strip():
        raise OrderError("请填写驳回原因")
    order = await get_qr_order(session, order_no)
    updated = await session.execute(
        update(Order)
        .where(Order.id == order.id, Order.status == "PAY_REVIEW")
        .values(
            status="PENDING_PAY",
            pay_review_note=reason.strip(),
            pay_proof_url=None,
            pay_channel=None,
        )
    )
    if updated.rowcount == 0:
        raise OrderError("仅待核收订单可驳回", status_code=409)
    await session.commit()
    await session.refresh(order)
    return order


async def save_qr_pay_proof(
    session: AsyncSession, order: Order, filename: str, content: bytes
) -> Order:
    updated = await session.execute(
        update(Order)
        .where(
            Order.id == order.id,
            Order.status.in_(AWAITING_PAYMENT),
            Order.pay_proof_count < 5,
        )
        .values(pay_proof_count=Order.pay_proof_count + 1)
    )
    if updated.rowcount == 0:
        await session.rollback()
        await session.refresh(order)
        if order.status not in AWAITING_PAYMENT:
            raise OrderError("当前订单状态不可上传付款截图", status_code=409)
        raise OrderError("每笔订单最多上传 5 张付款截图", status_code=429)
    try:
        order.pay_proof_url = await get_storage().save_image(filename, content)
        await session.commit()
    except (ValueError, OSError) as exc:
        await session.rollback()
        if isinstance(exc, ValueError):
            raise OrderError(str(exc)) from exc
        raise OrderError("付款截图保存失败，请稍后重试", status_code=503) from exc
    await session.refresh(order)
    return order


async def sync_order_pay_status(
    session: AsyncSession,
    order_no: str,
    pay_provider: PayProvider | None = None,
) -> Order:
    order = await session.scalar(select(Order).where(Order.order_no == order_no))
    if order is None:
        raise OrderError("订单不存在", status_code=404)
    if order.status != "PENDING_PAY":
        return order

    mode = order_pay_mode(order)
    provider = pay_provider or get_pay_provider(mode)
    res = await provider.query_order(order.order_no)
    session.add(
        PaymentLog(
            order_no=order.order_no,
            direction="QUERY",
            payload=json.dumps(res.raw or {"trade_state": res.trade_state}, ensure_ascii=False),
            status_code=200,
        )
    )
    await session.commit()

    if res.trade_state == "SUCCESS" and res.transaction_id and res.amount_total is not None:
        paid_at = datetime.now(timezone.utc)
        if res.paid_at_iso:
            try:
                paid_at = datetime.fromisoformat(res.paid_at_iso.replace("Z", "+00:00"))
            except ValueError:
                pass
        order, _ = await mark_order_paid(
            session,
            order_no=order.order_no,
            transaction_id=res.transaction_id,
            amount_fen=res.amount_total,
            paid_at=paid_at,
            expected_mode=mode,
        )
    return order


async def cancel_pending_order(
    session: AsyncSession,
    order_no: str,
    reason: str = "用户取消",
    close_remote: bool = True,
    pay_provider: PayProvider | None = None,
    notify_wecom: bool = False,
    allow_review: bool = False,
    expired_before: datetime | None = None,
) -> bool:
    """
    取消订单并回补库存。待核收仅可由后台显式取消。
    超时任务更新前重新检查期限，避免取消刚被驳回并获得重试窗口的订单。
    """
    order = await session.scalar(select(Order).where(Order.order_no == order_no))
    allowed_statuses = AWAITING_PAYMENT if allow_review else ("PENDING_PAY",)
    if order is None or order.status not in allowed_statuses:
        return False

    mode = order_pay_mode(order)
    provider = pay_provider or get_pay_provider(mode)
    close_remote = close_remote and mode != "qrcode"
    if close_remote:
        try:
            q = await provider.query_order(order.order_no)
            if q.trade_state == "SUCCESS" and q.transaction_id and q.amount_total is not None:
                await mark_order_paid(
                    session,
                    order_no=order.order_no,
                    transaction_id=q.transaction_id,
                    amount_fen=q.amount_total,
                )
                return False
        except Exception:
            # 查单失败时继续按超时/取消逻辑尝试关单，或由下一次任务处理
            pass

    conditions = [Order.id == order.id, Order.status.in_(allowed_statuses)]
    if expired_before is not None:
        conditions.append(pending_since() <= expired_before)
    result = await session.execute(
        update(Order)
        .where(*conditions)
        .execution_options(synchronize_session=False)
        .values(
            status="CANCELLED",
            cancel_reason=reason[:255],
            updated_at=datetime.now(timezone.utc),
        )
    )
    if result.rowcount == 0:
        await session.rollback()
        return False

    await release_order_stock(session, list(order.items))
    await session.commit()
    await get_cache().delete_prefix("packages:")

    if close_remote:
        try:
            await provider.close_order(order.order_no)
            session.add(
                PaymentLog(
                    order_no=order.order_no,
                    direction="CLOSE",
                    payload=json.dumps({"reason": reason}, ensure_ascii=False),
                    status_code=204,
                )
            )
            await session.commit()
        except Exception:
            pass

    if notify_wecom:
        await session.refresh(order)
        fire_and_forget_wecom(
            "CANCEL_REFUND",
            build_cancel_refund_markdown(order, "取消", reason),
            order_no=order.order_no,
        )
    return True


async def ship_order(
    session: AsyncSession,
    order_no: str,
    express_company: str,
    tracking_no: str,
) -> Order:
    order = await session.scalar(select(Order).where(Order.order_no == order_no))
    if order is None:
        raise OrderError("订单不存在", status_code=404)
    if order.status not in ("PAID", "SHIPPED"):
        raise OrderError(f"当前状态（{order.status}）不允许发货")

    now = datetime.now(timezone.utc)
    result = await session.execute(
        update(Order)
        .where(Order.id == order.id, Order.status.in_(["PAID", "SHIPPED"]))
        .values(
            status="SHIPPED",
            express_company=express_company.strip(),
            tracking_no=tracking_no.strip(),
            shipped_at=order.shipped_at or now,
            updated_at=now,
        )
    )
    if result.rowcount == 0:
        raise OrderError("订单状态已变化，请刷新后重试")
    await session.commit()
    await session.refresh(order)
    return order


async def mark_order_refunded(
    session: AsyncSession,
    order_no: str,
    reason: str,
) -> Order:
    if not reason.strip():
        raise OrderError("请填写退款原因")
    order = await session.scalar(select(Order).where(Order.order_no == order_no))
    if order is None:
        raise OrderError("订单不存在", status_code=404)
    if order.status not in ("PAID", "SHIPPED"):
        raise OrderError(f"当前状态（{order.status}）不可标记退款")

    result = await session.execute(
        update(Order)
        .where(Order.id == order.id, Order.status.in_(["PAID", "SHIPPED"]))
        .values(
            status="REFUNDED",
            refund_reason=reason.strip()[:255],
            updated_at=datetime.now(timezone.utc),
        )
    )
    if result.rowcount == 0:
        raise OrderError("订单状态已变化，请刷新后重试")

    await release_order_stock(session, list(order.items))
    await session.commit()
    await get_cache().delete_prefix("packages:")
    await session.refresh(order)

    fire_and_forget_wecom(
        "CANCEL_REFUND",
        build_cancel_refund_markdown(order, "退款", reason.strip()),
        order_no=order.order_no,
    )
    return order
