"""Unit tests for the weather provider's TTL cache (issue 09).

The cache is the line of defence between the orchestrator and the
upstream weather service. We test:
  - Miss → set → hit returns the stored value.
  - A stored None counts as a hit (so a failing provider isn't
    hammered on every request).
  - After the TTL elapses, the entry is gone and the next call
    re-fetches.
  - Two different rounded keys don't collide.
"""
import time

from app.weather.cache import TTLCache


class TestTTLCache:
    def test_miss_then_hit(self):
        c: TTLCache[float] = TTLCache(ttl_seconds=60.0)
        assert c.get((31.2, 121.5)) == (None, False)
        c.set((31.2, 121.5), 12.3)
        assert c.get((31.2, 121.5)) == (12.3, True)

    def test_stored_none_is_a_hit(self):
        # Distinguishing "no entry" from "entry == None" is the
        # whole reason `get` returns (value, hit) — verify it.
        c: TTLCache[float] = TTLCache(ttl_seconds=60.0)
        c.set((31.2, 121.5), None)
        assert c.get((31.2, 121.5)) == (None, True)

    def test_expired_entry_is_a_miss(self):
        c: TTLCache[float] = TTLCache(ttl_seconds=0.05)
        c.set((31.2, 121.5), 12.3)
        assert c.get((31.2, 121.5)) == (12.3, True)
        time.sleep(0.1)
        # Expired → miss AND the entry is removed.
        assert c.get((31.2, 121.5)) == (None, False)
        assert c.get((31.2, 121.5)) == (None, False)  # still gone

    def test_different_keys_dont_collide(self):
        c: TTLCache[float] = TTLCache(ttl_seconds=60.0)
        c.set((31.2, 121.5), 12.3)
        c.set((31.3, 121.5), 99.9)
        assert c.get((31.2, 121.5))[0] == 12.3
        assert c.get((31.3, 121.5))[0] == 99.9

    def test_clear_drops_everything(self):
        c: TTLCache[float] = TTLCache(ttl_seconds=60.0)
        c.set((31.2, 121.5), 12.3)
        c.set((31.3, 121.5), 99.9)
        c.clear()
        assert c.get((31.2, 121.5)) == (None, False)
        assert c.get((31.3, 121.5)) == (None, False)
