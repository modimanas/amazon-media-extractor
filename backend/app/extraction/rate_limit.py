"""Per-domain politeness limiter.

Uses Redis so that every Celery worker shares the same per-domain schedule; falls back
to an in-process limiter when Redis is not reachable (single-process dev / tests).
"""
from __future__ import annotations

import threading
import time

from ..config import get_settings


class RateLimiter:
    def wait(self, key: str, min_interval: float) -> None:  # pragma: no cover - interface
        raise NotImplementedError


class LocalRateLimiter(RateLimiter):
    def __init__(self) -> None:
        self._next: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, key: str, min_interval: float) -> None:
        if min_interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._next.get(key, 0.0))
            self._next[key] = slot + min_interval
        delay = slot - now
        if delay > 0:
            time.sleep(delay)


class RedisRateLimiter(RateLimiter):
    """Reserves the next free time slot for a key atomically with a Lua script."""

    SCRIPT = """
    local now = tonumber(ARGV[1])
    local interval = tonumber(ARGV[2])
    local nxt = tonumber(redis.call('GET', KEYS[1]) or '0')
    local slot = math.max(now, nxt)
    redis.call('SET', KEYS[1], tostring(slot + interval), 'PX', math.ceil((slot + interval - now) * 1000) + 60000)
    return tostring(slot - now)
    """

    def __init__(self, client) -> None:
        self.client = client
        self._script = client.register_script(self.SCRIPT)

    def wait(self, key: str, min_interval: float) -> None:
        if min_interval <= 0:
            return
        delay = float(self._script(keys=[f"ame:rl:{key}"], args=[time.time(), min_interval]))
        if delay > 0:
            time.sleep(delay)


_limiter: RateLimiter | None = None


def get_rate_limiter() -> RateLimiter:
    global _limiter
    if _limiter is None:
        try:
            import redis

            client = redis.Redis.from_url(get_settings().redis_url, socket_connect_timeout=2)
            client.ping()
            _limiter = RedisRateLimiter(client)
        except Exception:
            _limiter = LocalRateLimiter()
    return _limiter


def set_rate_limiter(limiter: RateLimiter | None) -> None:
    global _limiter
    _limiter = limiter
