from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Protocol

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class LockBackend(Protocol):
    async def acquire(self, name: str, ttl_seconds: int = 60) -> str | None: ...
    async def release(self, name: str, token: str) -> None: ...
    async def close(self) -> None: ...


class DbLockBackend:
    """基于数据库唯一键的轻量分布式锁（无 Redis 时使用）。"""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def acquire(self, name: str, ttl_seconds: int = 60) -> str | None:
        from app.models.entities import AppLock

        token = uuid.uuid4().hex
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=ttl_seconds)

        async with self._session_factory() as session:
            # 清理过期锁
            await session.execute(
                delete(AppLock).where(AppLock.lock_key == name, AppLock.expires_at <= now)
            )
            await session.commit()

            session.add(AppLock(lock_key=name, owner_token=token, expires_at=expires_at))
            try:
                await session.commit()
                return token
            except IntegrityError:
                await session.rollback()
                return None

    async def release(self, name: str, token: str) -> None:
        from app.models.entities import AppLock

        async with self._session_factory() as session:
            await session.execute(
                delete(AppLock).where(AppLock.lock_key == name, AppLock.owner_token == token)
            )
            await session.commit()

    async def close(self) -> None:
        return None


class RedisLockBackend:
    """基于 Redis SET NX PX 的分布式锁（配置 REDIS_URL 后自动启用）。"""

    _RELEASE_LUA = """
    if redis.call("get", KEYS[1]) == ARGV[1] then
        return redis.call("del", KEYS[1])
    else
        return 0
    end
    """

    def __init__(self, redis_url: str) -> None:
        import redis.asyncio as aioredis

        self._client = aioredis.from_url(redis_url, decode_responses=True)

    async def acquire(self, name: str, ttl_seconds: int = 60) -> str | None:
        token = uuid.uuid4().hex
        ok = await self._client.set(f"lock:{name}", token, nx=True, ex=ttl_seconds)
        return token if ok else None

    async def release(self, name: str, token: str) -> None:
        await self._client.eval(self._RELEASE_LUA, 1, f"lock:{name}", token)

    async def close(self) -> None:
        await self._client.aclose()


_lock_instance: LockBackend | None = None


def get_lock_backend() -> LockBackend:
    global _lock_instance
    if _lock_instance is None:
        from app.config import get_settings
        from app.db import async_session_factory

        redis_url = get_settings().redis_url
        _lock_instance = RedisLockBackend(redis_url) if redis_url else DbLockBackend(async_session_factory)
    return _lock_instance


def reset_lock_backend(backend: LockBackend | None = None) -> None:
    global _lock_instance
    _lock_instance = backend
