from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.core.locks import get_lock_backend
from app.db import async_session_factory
from app.tasks.jobs import (
    run_auto_complete_orders,
    run_close_expired_orders,
    run_daily_report,
    run_pay_review_reminders,
    run_ship_reminders,
)

logger = logging.getLogger("scheduler")


async def _with_leader_lock(lock_name: str, ttl: int, fn: Callable[[], Awaitable[None]]) -> None:
    lock = get_lock_backend()
    token = await lock.acquire(lock_name, ttl_seconds=ttl)
    if not token:
        logger.debug("Skip job %s: lock held by another worker", lock_name)
        return
    try:
        await fn()
    except Exception:
        logger.exception("Scheduled job %s failed", lock_name)
    finally:
        try:
            await lock.release(lock_name, token)
        except Exception:
            logger.exception("Failed to release lock %s", lock_name)


def create_scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="Asia/Shanghai")

    async def job_close_expired():
        async def _inner():
            async with async_session_factory() as session:
                await run_close_expired_orders(session)

        await _with_leader_lock("job:close_expired", 120, _inner)

    async def job_pay_review_remind():
        async def _inner():
            async with async_session_factory() as session:
                await run_pay_review_reminders(session)

        await _with_leader_lock("job:pay_review_remind", 120, _inner)

    async def job_ship_remind():
        async def _inner():
            async with async_session_factory() as session:
                await run_ship_reminders(session)

        await _with_leader_lock("job:ship_remind", 120, _inner)

    async def job_daily_report():
        async def _inner():
            async with async_session_factory() as session:
                await run_daily_report(session)

        await _with_leader_lock("job:daily_report", 300, _inner)

    async def job_auto_complete():
        async def _inner():
            async with async_session_factory() as session:
                await run_auto_complete_orders(session)

        await _with_leader_lock("job:auto_complete", 120, _inner)

    scheduler.add_job(job_close_expired, IntervalTrigger(minutes=5), id="close_expired", replace_existing=True)
    scheduler.add_job(
        job_pay_review_remind, IntervalTrigger(minutes=15), id="pay_review_remind", replace_existing=True
    )
    scheduler.add_job(job_ship_remind, IntervalTrigger(minutes=30), id="ship_remind", replace_existing=True)
    scheduler.add_job(job_daily_report, CronTrigger(hour=9, minute=0), id="daily_report", replace_existing=True)
    scheduler.add_job(job_auto_complete, CronTrigger(hour=2, minute=30), id="auto_complete", replace_existing=True)
    return scheduler
