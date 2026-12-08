"""Simple per-client fixed-window API rate limiting (Redis-backed, in-memory fallback)."""
import time

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from ..config import get_settings


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self.limit = get_settings().api_rate_limit_per_minute
        self._mem: dict[str, tuple[int, int]] = {}
        self._redis = None
        try:
            import redis

            r = redis.Redis.from_url(get_settings().redis_url, socket_connect_timeout=1)
            r.ping()
            self._redis = r
        except Exception:
            self._redis = None

    def _hit(self, key: str) -> int:
        window = int(time.time() // 60)
        if self._redis is not None:
            try:
                k = f"ame:api:{key}:{window}"
                n = self._redis.incr(k)
                if n == 1:
                    self._redis.expire(k, 70)
                return int(n)
            except Exception:
                pass
        w, n = self._mem.get(key, (window, 0))
        n = n + 1 if w == window else 1
        self._mem[key] = (window, n)
        return n

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if self.limit > 0 and path.startswith("/api/") and not path.startswith("/api/media/") and path != "/api/health":
            client = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "?")
            if self._hit(client) > self.limit:
                return JSONResponse({"detail": "Too many requests, slow down."}, status_code=429, headers={"Retry-After": "60"})
        return await call_next(request)
