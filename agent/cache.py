#!/usr/bin/env python3
"""Small thread-safe TTL/LRU cache for deterministic analysis results."""

from __future__ import annotations

import copy
import hashlib
import json
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class CacheStats:
    """Observable cache counters."""

    hits: int = 0
    misses: int = 0
    evictions: int = 0
    expirations: int = 0

    def to_dict(self) -> dict[str, int]:
        """Return cache counters as a plain dictionary."""

        return {
            "hits": self.hits,
            "misses": self.misses,
            "evictions": self.evictions,
            "expirations": self.expirations,
        }


class TTLCache:
    """A bounded, thread-safe cache with per-entry expiration."""

    def __init__(
        self,
        *,
        maxsize: int = 128,
        ttl_seconds: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialize cache capacity, TTL and a testable clock."""

        self.maxsize = max(1, maxsize)
        self.ttl_seconds = max(0.0, ttl_seconds)
        self.clock = clock
        self._items: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = threading.RLock()
        self.stats = CacheStats()

    def get(self, key: str) -> tuple[bool, Any]:
        """Return a deep-copied cached value and whether it was present."""

        with self._lock:
            item = self._items.get(key)
            if item is None:
                self.stats.misses += 1
                return False, None
            expires_at, value = item
            if self.clock() >= expires_at:
                self._items.pop(key, None)
                self.stats.expirations += 1
                self.stats.misses += 1
                return False, None
            self._items.move_to_end(key)
            self.stats.hits += 1
            return True, copy.deepcopy(value)

    def set(self, key: str, value: Any) -> None:
        """Store a deep-copied value and evict the least recently used entry."""

        with self._lock:
            self._items[key] = (
                self.clock() + self.ttl_seconds,
                copy.deepcopy(value),
            )
            self._items.move_to_end(key)
            while len(self._items) > self.maxsize:
                self._items.popitem(last=False)
                self.stats.evictions += 1

    def clear(self) -> None:
        """Remove all cached entries without resetting lifetime counters."""

        with self._lock:
            self._items.clear()

    def reset_stats(self) -> None:
        """Reset hit, miss, eviction and expiration counters."""

        with self._lock:
            self.stats = CacheStats()


def cache_key(**parts: Any) -> str:
    """Build a stable cache key from JSON-serializable request parts."""

    payload = json.dumps(
        parts,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
