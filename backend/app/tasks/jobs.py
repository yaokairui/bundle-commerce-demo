from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.entities import Order
from app.services.notify.wecom import (
    build_daily_report_markdown,
    build_pay_review_overdue_markdown,
    build_ship_remind_markdown,
    send_wecom_markdown,
)
from app.services.order_service import cancel_pending_order, pending_since
from app.services.pay.base import PayProvider

logger = logging.getLogger("scheduler_jobs")


async def run_close_expired_orders(
    session: AsyncSession,
    timeout_minutes: int | None = None,
    pay_provider: PayProvider | None = None,
) -> int:
    settings = get_settings()
    mins = timeout_minutes if timeout_minutes is not None else settings.order_pay_timeout_minutes
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=mins)

    order_nos = list(
        (
            await session.scalars(
                select(Order.order_no).where(
                    Order.status == "PENDING_PAY",
                    pending_since() <= cutoff,
                )
            )
        ).all()
    )
    closed_count = 0
    for order_no in order_nos:
        ok = await cancel_pending_order(
            session,
            order_no=order_no,
            reason=f"超过 {mins} 分钟未支付系统自动关单",
            close_remote=True,
            pay_provider=pay_provider,
            notify_wecom=False,
            expired_before=cutoff,
        )
        if ok:
            closed_count += 1
    if closed_count:
        logger.info("Auto-closed %d expired orders", closed_count)
    return closed_count


async def run_pay_review_reminders(session: AsyncSession) -> int:
    settings = get_settings()
    hours = settings.pay_review_remind_hours
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    needs_reminder = (
        Order.status == "PAY_REVIEW",
        Order.pay_claimed_at <= cutoff,
        Order.pay_review_reminded.is_(False),
    )
    orders = (await session.scalars(select(Order).where(*needs_reminder))).all()
    sent_count = 0

    for order in orders:
        result = await session.execute(
            update(Order)
            .where(Order.id == order.id, *needs_reminder)
            .execution_options(synchronize_session=False)
            .values(pay_review_reminded=True)
        )
        if not result.rowcount:
            continue
        await send_wecom_markdown(
            event_type="PAY_REVIEW_OVERDUE",
            content=build_pay_review_overdue_markdown(order, hours),
            order_no=order.order_no,
            session=session,
        )
        await session.commit()
        sent_count += 1

    return sent_count


async def run_ship_reminders(
    session: AsyncSession,
    levels: list[int] | None = None,
) -> int:
    settings = get_settings()
    hour_levels = levels if levels is not None else settings.ship_remind_hour_levels
    if not hour_levels:
        return 0

    now = datetime.now(timezone.utc)
    paid_orders = list(
        (
            await session.scalars(
                select(Order).where(Order.status == "PAID", Order.paid_at.is_not(None))
            )
        ).all()
    )

    sent_count = 0
    for order in paid_orders:
        paid_at = order.paid_at
        if paid_at is None:
            continue
        if paid_at.tzinfo is None:
            paid_at = paid_at.replace(tzinfo=timezone.utc)
        elapsed_hours = (now - paid_at).total_seconds() / 3600.0

        # 找到已达到且高于当前 ship_remind_level 的最高档位
        reached = [h for h in hour_levels if elapsed_hours >= h and h > order.ship_remind_level]
        if not reached:
            continue
        target_level = max(reached)

        # 条件更新防止并发重复推送
        res = await session.execute(
            update(Order)
            .where(
                Order.id == order.id,
                Order.status == "PAID",
                Order.ship_remind_level < target_level,
            )
            .values(ship_remind_level=target_level)
        )
        if res.rowcount == 0:
            continue

        msg = build_ship_remind_markdown(order, target_level)
        await send_wecom_markdown(
            event_type="SHIP_REMIND",
            content=msg,
            order_no=order.order_no,
            mention_mobiles=settings.mention_mobile_list,
            session=session,
        )
        await session.commit()
        sent_count += 1

    return sent_count


async def run_daily_report(session: AsyncSession) -> None:
    settings = get_settings()
    # 按北京时间计算昨日范围
    tz_cn = timezone(timedelta(hours=8))
    now_cn = datetime.now(tz_cn)
    today_start_cn = now_cn.replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday_start_utc = (today_start_cn - timedelta(days=1)).astimezone(timezone.utc)
    today_start_utc = today_start_cn.astimezone(timezone.utc)

    valid_statuses = ["PAID", "SHIPPED", "COMPLETED"]
    yesterday_row = (
        await session.execute(
            select(func.count(Order.id), func.coalesce(func.sum(Order.pay_amount), 0)).where(
                Order.status.in_(valid_statuses),
                Order.paid_at >= yesterday_start_utc,
                Order.paid_at < today_start_utc,
            )
        )
    ).one()
    yesterday_count = int(yesterday_row[0] or 0)
    yesterday_amount = int(yesterday_row[1] or 0)

    pending_ship_count = int(
        (
            await session.scalar(
                select(func.count(Order.id)).where(Order.status == "PAID")
            )
        )
        or 0
    )

    first_level = settings.ship_remind_hour_levels[0] if settings.ship_remind_hour_levels else 4
    overdue_cutoff = datetime.now(timezone.utc) - timedelta(hours=first_level)
    overdue_orders = list(
        (
            await session.scalars(
                select(Order)
                .where(Order.status == "PAID", Order.paid_at <= overdue_cutoff)
                .order_by(Order.paid_at.asc())
                .limit(20)
            )
        ).all()
    )

    pending_review_count = await session.scalar(
        select(func.count(Order.id)).where(Order.status == "PAY_REVIEW")
    )
    msg = build_daily_report_markdown(
        yesterday_count=yesterday_count,
        yesterday_amount_fen=yesterday_amount,
        pending_ship_count=pending_ship_count,
        overdue_orders=overdue_orders,
        pending_review_count=int(pending_review_count or 0),
    )
    await send_wecom_markdown("DAILY", msg, session=session)
    await session.commit()


async def run_auto_complete_orders(session: AsyncSession) -> int:
    settings = get_settings()
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.auto_complete_days)
    now = datetime.now(timezone.utc)
    res = await session.execute(
        update(Order)
        .where(Order.status == "SHIPPED", Order.shipped_at <= cutoff)
        .values(status="COMPLETED", completed_at=now, updated_at=now)
    )
    await session.commit()
    return int(res.rowcount or 0)
