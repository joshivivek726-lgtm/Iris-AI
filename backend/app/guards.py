"""Request guards: Origin check for state-changing requests and a per-client rate limit."""
import os
import threading
import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

STATE_CHANGING = {"POST", "PUT", "PATCH", "DELETE"}
LIMITED_PATHS = {"/api/chat", "/api/transcribe", "/api/speak", "/api/voice-chat", "/api/register"}


class GuardMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, allowed_origins=(), limit_per_minute=None, window_seconds=60.0):
        super().__init__(app)
        self.allowed = set(allowed_origins)
        self.limit = limit_per_minute if limit_per_minute is not None else int(os.getenv("RATE_LIMIT_PER_MIN", "30"))
        self.window = window_seconds
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    async def dispatch(self, request, call_next):
        if request.method in STATE_CHANGING:
            origin = request.headers.get("origin")
            if origin is not None and origin not in self.allowed:
                return JSONResponse({"detail": "Origin not allowed"}, status_code=403)

        if self.limit > 0 and request.method == "POST" and request.url.path.rstrip("/") in LIMITED_PATHS:
            key = request.client.host if request.client else "unknown"
            now = time.monotonic()
            with self.lock:
                q = self.hits[key]
                while q and now - q[0] > self.window:
                    q.popleft()
                if len(q) >= self.limit:
                    retry = max(1, int(self.window - (now - q[0])) + 1)
                    return JSONResponse(
                        {"detail": "Too many requests"},
                        status_code=429,
                        headers={"Retry-After": str(retry)},
                    )
                q.append(now)
        return await call_next(request)
