"""Rate limiting: Redis fixed window when available, in-process sliding window otherwise."""
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from app.core.cache import get_cache
from app.core.config import get_settings

_local: dict[str, deque] = defaultdict(deque)


def client_ip(request: Request) -> str:
    """The caller's address. X-Forwarded-For is written by whoever sends the request, so it is believed only as far as our own
    proxies wrote it: with N trusted proxies, the Nth value from the right. Anything further left could be invented."""
    peer = request.client.host if request.client else "unknown"
    hops = get_settings().trusted_proxy_hops
    if hops <= 0:
        return peer
    chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    return chain[-hops] if len(chain) >= hops else peer


async def _hit(key: str, limit: int, window: int = 60) -> bool:
    count = await get_cache().incr_window(f"rl:{key}", window)
    if count is not None:
        return count <= limit
    now = time.monotonic()
    q = _local[key]
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        return False
    q.append(now)
    return True


def reset_local_limits() -> None:
    _local.clear()


def rate_limit(scope: str, per_minute_attr: str = "rate_limit_default_per_minute"):
    async def dependency(request: Request) -> None:
        s = get_settings()
        if not s.rate_limit_enabled:
            return
        limit = getattr(s, per_minute_attr)
        if not await _hit(f"{scope}:{client_ip(request)}", limit):
            raise HTTPException(status_code=429, detail="Too many requests. Please slow down.", headers={"Retry-After": "60"})

    return dependency


auth_rate_limit = rate_limit("auth", "rate_limit_auth_per_minute")
default_rate_limit = rate_limit("api")


async def user_rate_limit(scope: str, user_id, per_minute: int, detail: str = "You're writing very quickly. Please wait a minute and try again.") -> None:
    """Per-reader allowance, so one reader on a shared network can't be locked out by another."""
    if not get_settings().rate_limit_enabled:
        return
    if not await _hit(f"{scope}:user:{user_id}", per_minute):
        raise HTTPException(status_code=429, detail=detail, headers={"Retry-After": "60"})
