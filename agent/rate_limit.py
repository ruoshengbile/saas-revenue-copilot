#!/usr/bin/env python3
"""In-process token-bucket rate limiting keyed by authenticated user."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable


@dataclass
class _Bucket:
    tokens: float
    updated_at: float


class UserRateLimiter:
    """Limit each user to a configurable request rate and burst size."""

    def __init__(
        self,
        *,
        capacity: float = 10.0,
        refill_per_second: float = 1.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize per-user token buckets."""

        self.capacity = max(capacity, 1.0)
        self.refill_per_second = max(refill_per_second, 0.01)
        self.clock = clock
        self._buckets: dict[str, _Bucket] = {}
        self._lock = threading.Lock()

    def allow(self, user_id: str) -> bool:
        """Consume one token and return whether the request is allowed."""

        now = self.clock()
        with self._lock:
            bucket = self._buckets.setdefault(
                user_id,
                _Bucket(tokens=self.capacity, updated_at=now),
            )
            elapsed = max(now - bucket.updated_at, 0.0)
            bucket.tokens = min(
                self.capacity,
                bucket.tokens + elapsed * self.refill_per_second,
            )
            bucket.updated_at = now
            if bucket.tokens < 1.0:
                return False
            bucket.tokens -= 1.0
            return True
