"""Friendly rate limiting + retry/backoff for stock site requests."""

from __future__ import annotations

import random
import threading
import time
from typing import Callable, TypeVar

T = TypeVar("T")


class RateLimiter:
    """
    Ensures a minimum gap between outbound requests (thread-safe).
    Also provides exponential backoff helpers for 429/5xx failures.
    """

    def __init__(
        self,
        min_interval_sec: float = 0.75,
        jitter_sec: float = 0.25,
        max_retries: int = 4,
    ):
        self.min_interval = max(0.1, float(min_interval_sec))
        self.jitter = max(0.0, float(jitter_sec))
        self.max_retries = max(1, int(max_retries))
        self._lock = threading.Lock()
        self._last = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            gap = self.min_interval + random.uniform(0, self.jitter)
            due = self._last + gap
            sleep_for = due - now
            if sleep_for > 0:
                time.sleep(sleep_for)
            self._last = time.monotonic()

    def call(self, fn: Callable[[], T], label: str = "request") -> T:
        """Run fn with pacing + retries on common transient failures."""
        last_err: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            self.wait()
            try:
                return fn()
            except Exception as e:
                last_err = e
                msg = str(e).lower()
                retriable = any(
                    x in msg
                    for x in (
                        "429",
                        "rate",
                        "timeout",
                        "timed out",
                        "503",
                        "502",
                        "connection",
                        "reset",
                        "temporarily",
                    )
                )
                if not retriable or attempt >= self.max_retries:
                    raise
                backoff = min(20.0, (1.6 ** attempt) + random.uniform(0, 0.5))
                time.sleep(backoff)
        raise RuntimeError(f"{label} failed after retries: {last_err}")


# Shared default limiter for stock HTTP
default_limiter = RateLimiter(min_interval_sec=0.7, jitter_sec=0.3, max_retries=4)
