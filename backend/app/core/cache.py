"""Redis cache with graceful degradation: a Redis outage never breaks a request."""
import json
import logging
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class Cache:
    def __init__(self, url: str):
        self._client = None
        if url:
            import redis.asyncio as redis

            self._client = redis.from_url(url, decode_responses=True, socket_timeout=1.5, socket_connect_timeout=1.5)

    @property
    def enabled(self) -> bool:
        return self._client is not None

    async def get_json(self, key: str) -> Any | None:
        if not self._client:
            return None
        try:
            raw = await self._client.get(key)
            return json.loads(raw) if raw else None
        except Exception as exc:  # noqa: BLE001
            logger.warning("cache get failed: %s", type(exc).__name__)
            return None

    async def set_json(self, key: str, value: Any, ttl: int = 300) -> None:
        if not self._client:
            return
        try:
            await self._client.set(key, json.dumps(value, default=str), ex=ttl)
        except Exception as exc:  # noqa: BLE001
            logger.warning("cache set failed: %s", type(exc).__name__)

    async def delete(self, *keys: str) -> None:
        if not self._client or not keys:
            return
        try:
            await self._client.delete(*keys)
        except Exception as exc:  # noqa: BLE001
            logger.warning("cache delete failed: %s", type(exc).__name__)

    async def incr_window(self, key: str, window_seconds: int) -> int | None:
        """Fixed-window counter for the rate limiter. None => Redis unavailable."""
        if not self._client:
            return None
        try:
            pipe = self._client.pipeline()
            pipe.incr(key)
            pipe.expire(key, window_seconds, nx=True)
            count, _ = await pipe.execute()
            return int(count)
        except Exception as exc:  # noqa: BLE001
            logger.warning("cache incr failed: %s", type(exc).__name__)
            return None

    async def acquire_lock(self, key: str, ttl: int) -> bool:
        """Best-effort distributed lock for workers. Without Redis, always granted."""
        if not self._client:
            return True
        try:
            return bool(await self._client.set(f"lock:{key}", "1", ex=ttl, nx=True))
        except Exception:  # noqa: BLE001
            return True


_cache: Cache | None = None


def get_cache() -> Cache:
    global _cache
    if _cache is None:
        _cache = Cache(get_settings().redis_url)
    return _cache


def reset_cache() -> None:
    global _cache
    _cache = None


# Key helpers. Private data ALWAYS carries the user id.
def edition_key(user_id, date, budget: int, scope: str = "") -> str:
    return f"edition:user_{user_id}:{date}:{budget}:{scope or 'global'}"


def search_key(q: str, mode: str, page: int, size: int) -> str:
    return f"search:{mode}:{page}:{size}:{q.strip().lower()}"
