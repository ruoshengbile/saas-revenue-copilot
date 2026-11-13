from __future__ import annotations

import unittest

from agent.cache import TTLCache, cache_key


class TTLCacheTest(unittest.TestCase):
    def test_entries_expire_after_ttl(self) -> None:
        now = {"value": 0.0}
        cache = TTLCache(ttl_seconds=10, clock=lambda: now["value"])
        cache.set("key", {"value": 1})

        self.assertTrue(cache.get("key")[0])
        now["value"] = 10.0
        found, value = cache.get("key")

        self.assertFalse(found)
        self.assertIsNone(value)
        self.assertEqual(cache.stats.expirations, 1)

    def test_lru_eviction_and_stable_keys(self) -> None:
        cache = TTLCache(maxsize=2)
        cache.set("a", 1)
        cache.set("b", 2)
        cache.get("a")
        cache.set("c", 3)

        self.assertTrue(cache.get("a")[0])
        self.assertFalse(cache.get("b")[0])
        self.assertEqual(cache.stats.evictions, 1)
        self.assertEqual(
            cache_key(action="forecast", horizon=3),
            cache_key(horizon=3, action="forecast"),
        )


if __name__ == "__main__":
    unittest.main()
