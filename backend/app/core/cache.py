from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Protocol


class CacheBackend(Protocol):
    async def get(self, key: str) -> Any | None: ...
    async def set(self, key: str, value: Any, ttl: int = 60) -> None: ...
    async def increment(self, key: str, ttl: int) -> int: ...
    async def delete(self, key: str) -> None: ...
    async def delete_prefix(self, prefix: str) -> None: ...
    async def close(self) -> None: ...


class MemoryCache:
    """进程内 TTL 缓存，单进程部署默认使用。"""

    def __init__(self) -> None:
        self._store: dict[str, tuple[float, Any]] = {}
        self._lock = asyncio.Lock()
        self._last_prune = time.monotonic()

    async def get(self, key: str) -> Any | None:
        async with self._lock:
            item = self._store.get(key)
            if not item:
                return None
            expire_at, value = item
            if time.monotonic() >= expire_at:
                self._store.pop(key, None)
                return None
            return value

    async def set(self, key: str, value: Any, ttl: int = 60) -> None:
        async with self._lock:
            self._store[key] = (time.monotonic() + ttl, value)

    async def increment(self, key: str, ttl: int) -> int:
        async with self._lock:
            now = time.monotonic()
            if now - self._last_prune >= 60:
                self._store = {k: item for k, item in self._store.items() if item[0] > now}
                self._last_prune = now
            expire_at, count = self._store.get(key, (0, 0))
            if expire_at <= now:
                expire_at, count = now + ttl, 0
            count += 1
            self._store[key] = (expire_at, count)
            return count

    async def delete(self, key: str) -> None:
        async with self._lock:
            self._store.pop(key, None)

    async def delete_prefix(self, prefix: str) -> None:
        async with self._lock:
            keys = [k for k in self._store if k.startswith(prefix)]
            for k in keys:
                self._store.pop(k, None)

    async def close(self) -> None:
        self._store.clear()


class RedisCache:
    """Redis 缓存实现；当配置 REDIS_URL 时自动启用。"""

    def __init__(self, redis_url: str) -> None:
        import redis.asyncio as aioredis

        self._client = aioredis.from_url(redis_url, decode_responses=True)

    async def get(self, key: str) -> Any | None:
        raw = await self._client.get(key)
        if raw is None:
            return None
        return json.loads(raw)

    async def set(self, key: str, value: Any, ttl: int = 60) -> None:
        await self._client.set(key, json.dumps(value, ensure_ascii=False), ex=ttl)

    async def increment(self, key: str, ttl: int) -> int:
        return await self._client.eval(
            """
            local count = redis.call('INCR', KEYS[1])
            if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
            return count
            """,
            1,
            key,
            ttl,
        )

    async def delete(self, key: str) -> None:
        await self._client.delete(key)

    async def delete_prefix(self, prefix: str) -> None:
        cursor = 0
        pattern = f"{prefix}*"
        while True:
            cursor, keys = await self._client.scan(cursor=cursor, match=pattern, count=100)
            if keys:
                await self._client.delete(*keys)
            if cursor == 0:
                break

    async def close(self) -> None:
        await self._client.aclose()


_cache_instance: CacheBackend | None = None


def build_cache(redis_url: str) -> CacheBackend:
    if redis_url:
        return RedisCache(redis_url)
    return MemoryCache()


def get_cache() -> CacheBackend:
    global _cache_instance
    if _cache_instance is None:
        from app.config import get_settings

        _cache_instance = build_cache(get_settings().redis_url)
    return _cache_instance


def reset_cache(cache: CacheBackend | None = None) -> None:
    global _cache_instance
    _cache_instance = cache
