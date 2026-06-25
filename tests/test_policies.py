"""Unit tests for all cache eviction policies."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from src.cache import FIFO, LRU, SIEVE, S3FIFO

ALL_POLICIES = [FIFO, LRU, SIEVE, S3FIFO]


# ── Shared invariants ─────────────────────────────────────────────────────

class TestInvariants:
    @pytest.mark.parametrize("Cls", ALL_POLICIES)
    def test_capacity_never_exceeded(self, Cls):
        cache = Cls(capacity=5)
        for i in range(50):
            cache.access(i % 20)
            assert len(cache) <= 5

    @pytest.mark.parametrize("Cls", ALL_POLICIES)
    def test_stats_accounting(self, Cls):
        cache = Cls(capacity=3)
        for key in [1, 2, 3, 1, 4, 1]:
            cache.access(key)
        s = cache.stats
        assert s.total_requests == 6
        assert s.hits + s.misses == s.total_requests

    @pytest.mark.parametrize("Cls", ALL_POLICIES)
    def test_empty_cache_is_miss(self, Cls):
        cache = Cls(capacity=4)
        assert cache.access("x") == False
        assert cache.stats.misses == 1

    @pytest.mark.parametrize("Cls", ALL_POLICIES)
    def test_repeated_key_is_hit(self, Cls):
        cache = Cls(capacity=4)
        cache.access("a")
        assert cache.access("a") == True

    @pytest.mark.parametrize("Cls", ALL_POLICIES)
    def test_invalid_capacity(self, Cls):
        with pytest.raises(Exception):
            Cls(capacity=0)

    @pytest.mark.parametrize("Cls", ALL_POLICIES)
    def test_miss_ratio_in_range(self, Cls):
        cache = Cls(capacity=3)
        for i in range(20):
            cache.access(i % 10)
        assert 0.0 <= cache.stats.miss_ratio <= 1.0

    @pytest.mark.parametrize("Cls", ALL_POLICIES)
    def test_byte_miss_ratio(self, Cls):
        """Byte miss ratio must equal miss ratio when all sizes are equal."""
        cache = Cls(capacity=3)
        for i in range(20):
            cache.access(i % 7, obj_size=100)
        s = cache.stats
        assert abs(s.byte_miss_ratio - s.miss_ratio) < 1e-9

    @pytest.mark.parametrize("Cls", ALL_POLICIES)
    def test_reset_stats(self, Cls):
        cache = Cls(capacity=5)
        for i in range(30):
            cache.access(i % 10)
        cache.reset_stats()
        assert cache.stats.total_requests == 0
        assert cache.stats.hits == 0


# ── FIFO ──────────────────────────────────────────────────────────────────

class TestFIFO:
    def test_evicts_oldest(self):
        cache = FIFO(capacity=2)
        cache.access("a")
        cache.access("b")
        cache.access("c")           # a evicted
        assert cache.access("a") == False

    def test_no_metadata_update_on_hit(self):
        # FIFO does not refresh on hit: a was inserted first, so a is evicted
        # even though it was accessed more recently than b.
        cache = FIFO(capacity=2)
        cache.access("a")
        cache.access("b")
        cache.access("a")           # hit — should NOT refresh a's insertion order
        cache.access("c")           # a evicted (oldest insertion); cache = {b, c}
        # Check cache state WITHOUT re-inserting anything
        # Re-access b: should hit (it was not evicted)
        # Re-access a: would be a miss but accessing b first to confirm
        assert cache.access("b") == True   # b still in cache
        assert cache.access("c") == True   # c still in cache


# ── LRU ───────────────────────────────────────────────────────────────────

class TestLRU:
    def test_evicts_lru(self):
        cache = LRU(capacity=2)
        cache.access("a")
        cache.access("b")
        cache.access("a")           # a is now MRU; b is LRU
        cache.access("c")           # b evicted
        assert cache.access("b") == False
        assert cache.access("c") == True

    def test_thrashing(self):
        """Sequential scan larger than cache → 100% miss rate."""
        cap   = 3
        cache = LRU(capacity=cap)
        trace = list(range(cap + 1)) * 10
        for k in trace:
            cache.access(k)
        assert cache.stats.miss_ratio == 1.0


# ── SIEVE ─────────────────────────────────────────────────────────────────

class TestSIEVE:
    def test_second_chance_for_visited(self):
        cache = SIEVE(capacity=3)
        cache.access(1)
        cache.access(2)
        cache.access(3)
        cache.access(1)             # mark 1 visited
        cache.access(4)             # eviction scan: 1 gets second chance
        assert cache.access(1) == True

    def test_unvisited_evicted_first(self):
        cache = SIEVE(capacity=2)
        cache.access("x")
        cache.access("y")
        cache.access("y")           # y is visited
        cache.access("z")           # x (unvisited) evicted, not y
        assert cache.access("y") == True
        assert cache.access("x") == False


# ── S3-FIFO ───────────────────────────────────────────────────────────────

class TestS3FIFO:
    def test_one_hit_wonder_not_promoted(self):
        cache = S3FIFO(capacity=10, small_ratio=0.1)
        cache.access("singleton")
        for i in range(5):
            cache.access(f"filler_{i}")
        assert "singleton" not in cache._in_main

    def test_frequent_object_promoted(self):
        # small_cap=1, main_cap=9
        cache = S3FIFO(capacity=10, small_ratio=0.1)
        cache.access("hot")
        cache.access("hot")         # freq = 1 → will be promoted on eviction
        cache.access("other")       # triggers eviction of "hot" from small → main
        assert "hot" in cache._in_main

    def test_ghost_hit_goes_to_main(self):
        cache = S3FIFO(capacity=10, small_ratio=0.1)
        cache.access("obj")         # enters small, freq=0
        cache.access("fill")        # obj evicted from small → ghost
        cache.access("obj")         # ghost hit → main
        assert "obj" in cache._in_main

    def test_capacity_respected(self):
        cache = S3FIFO(capacity=5, small_ratio=0.2)
        for i in range(100):
            cache.access(i)
            assert len(cache) <= 5


# ── Cross-policy ──────────────────────────────────────────────────────────

class TestCrossPolicy:
    def test_all_same_trace(self):
        trace = list(range(10)) * 5 + [0, 0, 0, 1, 1, 1]
        for Cls in ALL_POLICIES:
            cache = Cls(capacity=5)
            for k in trace:
                cache.access(k)
            s = cache.stats
            assert s.total_requests == len(trace)
            assert 0 <= s.miss_ratio <= 1

    def test_lru_beats_fifo_on_recency(self):
        cap   = 3
        trace = list(range(10)) + [8, 9] * 50
        fifo  = FIFO(capacity=cap)
        lru   = LRU(capacity=cap)
        for k in trace:
            fifo.access(k)
            lru.access(k)
        assert lru.stats.miss_ratio <= fifo.stats.miss_ratio + 0.05


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
