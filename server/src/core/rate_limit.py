"""Per-process in-memory brute-force limiter for auth endpoints.

Keeps a sliding window of recent attempts per (client IP, email, purpose)
triple in a plain dict. Good enough for this single-worker student
deployment; a multi-worker/multi-instance deploy would need a shared store
(Redis) instead, since each process would otherwise keep its own counters.

Also note: `request.client.host` can collapse to one address for every
client behind a reverse proxy (e.g. Render) unless `X-Forwarded-For` is
trusted, so the per-IP half of this limit may be weaker in that deployment.
"""

import time
from collections import defaultdict

from fastapi import HTTPException, Request, status

from src.core.config import get_settings


class AuthRateLimiter:
    def __init__(self) -> None:
        self._attempts: dict[tuple[str, str, str], list[float]] = defaultdict(list)

    def _recent(
        self, key: tuple[str, str, str], window_seconds: float, now: float
    ) -> list[float]:
        attempts = [t for t in self._attempts[key] if now - t < window_seconds]
        self._attempts[key] = attempts
        return attempts

    def check(self, key: tuple[str, str, str]) -> None:
        settings = get_settings()
        window_seconds = settings.rate_limit_window_minutes * 60
        now = time.monotonic()
        attempts = self._recent(key, window_seconds, now)
        if len(attempts) >= settings.rate_limit_max_attempts:
            retry_minutes = max(
                1, int((window_seconds - (now - attempts[0])) // 60) + 1
            )
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"Too many attempts, try again in {retry_minutes} minute(s)",
            )

    def record(self, key: tuple[str, str, str]) -> None:
        self._attempts[key].append(time.monotonic())

    def reset(self) -> None:
        self._attempts.clear()


auth_rate_limiter = AuthRateLimiter()


def _key(request: Request, email: str, purpose: str) -> tuple[str, str, str]:
    ip = request.client.host if request.client else "unknown"
    return ip, email.lower(), purpose


def check_rate_limit(request: Request, email: str, purpose: str) -> None:
    auth_rate_limiter.check(_key(request, email, purpose))


def record_attempt(request: Request, email: str, purpose: str) -> None:
    auth_rate_limiter.record(_key(request, email, purpose))
