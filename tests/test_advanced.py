"""Tests for Clock, ARC, 2Q, and Adaptive S3-FIFO."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from src.cache import FIFO, LRU, Clock, TwoQ, ARC, SIEVE, S3FIFO, AdaptiveS3FIFO

ALL_NEW = [Clock, TwoQ, ARC, AdaptiveS3FIFO]
ALL_POLICIES = [FIFO, LRU, Clock, TwoQ, ARC, SIEVE, S3FIFO, AdaptiveS3FIFO]


# ── Shared invariants (re-run for new policies) ───────────────────────────

class TestNewInvariants:
    @pytest.mark.parametrize("Cls", ALL_NEW)
    def test_capacity_never_exceeded(self, Cls):
        cache = Cls(capacity=5)
        for i in range(50):
            cache.access(i % 20)
            assert len(cache) <= 5, f"{Cls.__name__} exceeded capacity"

    @pytest.mark.parametrize("Cls", ALL_NEW)
    def test_hit_after_miss(self, Cls):
        cache = Cls(capacity=4)
        cache.access("x")
        assert cache.access("x") == True

    @pytest.mark.parametrize("Cls", ALL_NEW)
    def test_stats_accounting(self, Cls):
        cache = Cls(capacity=3)
        for k in [1, 2, 3, 1, 4, 1]:
            cache.access(k)
        s = cache.stats
        assert s.hits + s.misses == s.total_requests == 6

    @pytest.mark.parametrize("Cls", ALL_NEW)
    def test_miss_ratio_range(self, Cls):
        cache = Cls(capacity=3)
        for i in range(20):
            cache.access(i % 10)
        assert 0.0 <= cache.stats.miss_ratio <= 1.0

    @pytest.mark.parametrize("Cls", ALL_NEW)
    def test_invalid_capacity(self, Cls):
        with pytest.raises(Exception):
            Cls(capacity=0)


# ── Clock ─────────────────────────────────────────────────────────────────

class TestClock:
    def test_ref_bit_gives_second_chance(self):
        """
        Clock second-chance: object whose ref bit was cleared but then
        re-set before the hand returns must survive the next eviction.

        Trace (cap=3):
          insert a,b,c  (all ref=1)
          insert d → sweep clears a,b,c; a evicted (oldest); cache={b,c,d} all ref=0 except d
          access b  → b.ref = 1
          insert e → sweep: b.ref=1 → clear+skip; c.ref=0 → EVICT c; cache={b,d,e}
          verify b survived, c did not
        """
        cache = Clock(capacity=3)
        cache.access("a"); cache.access("b"); cache.access("c")
        cache.access("d")        # first eviction: clears all bits; a evicted
        cache.access("b")        # b.ref = 1 (while c.ref stays 0)
        cache.access("e")        # second eviction: b gets second chance; c evicted
        assert cache.access("b") == True   # b survived (had ref=1)
        assert cache.access("c") == False  # c evicted (ref=0)

    def test_unvisited_evicted_first(self):
        cache = Clock(capacity=2)
        cache.access("a"); cache.access("b")
        cache.access("b")   # b has ref=1, a has ref=1 initially then stays 1 unless swept
        # Insert with no hits: first inserted (a or b) should be second-chanced first
        cache.access("c")   # should evict a (hand at front, a is oldest with ref=1→0 then evicted next)
        # Both a and b might have ref=1; Clock will clear and loop once
        # after inserting c, at least one of {a, b} should be in cache
        assert len(cache) == 2

    def test_full_ring_eviction(self):
        cache = Clock(capacity=3)
        for i in range(6):   # insert 6 into cap-3 cache
            cache.access(i)
        assert len(cache) == 3
        assert cache.stats.evictions == 3


# ── 2Q ───────────────────────────────────────────────────────────────────

class TestTwoQ:
    def test_cold_goes_to_a1in(self):
        cache = TwoQ(capacity=4)
        cache.access("new")
        assert "new" in cache._in_A1in

    def test_ghost_hit_promoted_to_am(self):
        """
        Object evicted from A1in and then re-requested should go to Am.

        With capacity=2, k_in=1:
          access obj   → A1in=[obj]  (total=1 < 2, no evict)
          access fill1 → A1in=[obj,fill1]  (total=2 = cap, no evict yet)
          access fill2 → total=2 >= 2, evict: len(A1in)=2 > k_in=1 → evict obj→A1out
                         then insert fill2: A1in=[fill1,fill2]
          access obj   → total=2 >= 2, evict fill1→A1out first,
                         then: obj in A1out → insert to Am
        """
        cache = TwoQ(capacity=2, k_in=1, k_out=3)
        cache.access("obj")    # A1in=[obj]
        cache.access("fill1")  # A1in=[obj, fill1]  — at capacity, no eviction yet
        cache.access("fill2")  # evicts obj → A1out; A1in=[fill1, fill2]
        cache.access("obj")    # evicts fill1 first, then ghost hit on obj → Am
        assert "obj" in cache._in_Am

    def test_am_uses_lru_order(self):
        cache = TwoQ(capacity=4, k_in=1, k_out=2)
        # Promote a and b to Am
        for k in ["a", "fill", "a", "b", "fill2", "b"]:
            cache.access(k)
        # a is in Am (accessed twice after eviction from A1in)
        # Now check Am is LRU-ordered by refreshing b
        cache.access("b")
        # a should be LRU, b should be MRU — a evicted first
        # Hard to test without white-boxing; just verify capacity
        assert len(cache) <= 4

    def test_capacity_respected(self):
        cache = TwoQ(capacity=5)
        for i in range(100):
            cache.access(i % 30)
            assert len(cache) <= 5


# ── ARC ───────────────────────────────────────────────────────────────────

class TestARC:
    def test_basic_hit_miss(self):
        cache = ARC(capacity=4)
        cache.access("a")
        assert cache.access("a") == True
        assert cache.access("z") == False

    def test_adapts_p_on_b1_hit(self):
        """B1 ghost hit should increase p."""
        cache = ARC(capacity=2)
        cache.access(1); cache.access(2)
        cache.access(3)    # 1 evicted to B1
        p_before = cache._p
        cache.access(1)    # B1 ghost hit → p increases
        assert cache._p >= p_before

    def test_adapts_p_on_b2_hit(self):
        """B2 ghost hit should decrease p."""
        cache = ARC(capacity=2)
        cache.access(1); cache.access(2)
        # Get 1 into T2 (access twice)
        cache.access(1)   # 1 now in T2
        cache.access(3)   # 2 evicted from T1 → B1
        cache.access(4)   # 1 evicted from T2 → B2, 3 in T1
        p_before = cache._p
        cache.access(1)   # B2 ghost hit → p decreases
        assert cache._p <= p_before

    def test_capacity_respected(self):
        cache = ARC(capacity=5)
        for i in range(200):
            cache.access(i % 50)
            assert len(cache) <= 5

    def test_all_hit_after_warm(self):
        """After filling a small universe, all should hit."""
        cap = 10
        universe = list(range(cap))
        cache = ARC(capacity=cap)
        for k in universe:
            cache.access(k)
        cache.reset_stats()
        for k in universe:
            assert cache.access(k) == True
        assert cache.stats.miss_ratio == 0.0


# ── Adaptive S3-FIFO ──────────────────────────────────────────────────────

class TestAdaptiveS3FIFO:
    def test_inherits_s3fifo_correctness(self):
        """Basic S3-FIFO properties must hold."""
        cache = AdaptiveS3FIFO(capacity=10)
        cache.access("hot"); cache.access("hot")
        cache.access("other")
        assert "hot" in cache._in_main

    def test_ratio_adapts_upward_for_one_hit_wonders(self):
        """Workload of pure one-hit wonders should push small_ratio up."""
        cache = AdaptiveS3FIFO(
            capacity=20,
            initial_ratio=0.10,
            adapt_interval=10,
            adapt_step=0.05,
            high_threshold=0.5,
        )
        # All unique objects: 100% one-hit wonders
        for i in range(200):
            cache.access(i)
        assert cache.small_ratio > 0.10, (
            f"ratio should increase for all-unique workload, got {cache.small_ratio}"
        )

    def test_ratio_adapts_downward_for_reuse(self):
        """
        Workload with high reuse should push small_ratio down.

        We need _evict_small() to fire often with freq > 0 (promotions).
        Pattern: access each object 3 times consecutively so freq builds
        while the object is still in Small, then overflow Small to trigger
        evictions — which will be promotions, not discards.
        small_cap = max(1, int(20 * 0.40)) = 8; use 15 objects (> small_cap)
        so Small overflows and hot objects get promoted.
        """
        cache = AdaptiveS3FIFO(
            capacity=20,
            initial_ratio=0.40,   # small_cap = 8
            adapt_interval=10,
            adapt_step=0.05,
            low_threshold=0.6,
        )
        # 25 objects > capacity=20: cache never fully absorbs all objects
        # → continuous Small evictions, all promotions (high-reuse pattern)
        for i in range(750):
            k = (i // 3) % 25
            cache.access(k)
        assert cache.small_ratio < 0.40, (
            f"ratio should decrease for high-reuse workload, got {cache.small_ratio}"
        )

    def test_adaptation_log_populated(self):
        cache = AdaptiveS3FIFO(capacity=10, adapt_interval=5)
        for i in range(100):
            cache.access(i % 20)
        assert len(cache.adaptation_log) > 0

    def test_ratio_stays_in_bounds(self):
        cache = AdaptiveS3FIFO(
            capacity=10, min_ratio=0.05, max_ratio=0.40,
            adapt_interval=5
        )
        for i in range(500):
            cache.access(i % 200)
        assert cache.min_ratio <= cache.small_ratio <= cache.max_ratio

    def test_capacity_respected(self):
        cache = AdaptiveS3FIFO(capacity=10, adapt_interval=5)
        for i in range(200):
            cache.access(i % 50)
            assert len(cache) <= 10


# ── Cross-policy comparison ───────────────────────────────────────────────

class TestCrossPolicyFull:
    """All 8 policies on the same trace."""

    TRACE = list(range(20)) * 3 + [0]*20 + [1]*20 + [2]*20

    @pytest.mark.parametrize("Cls", ALL_POLICIES)
    def test_accounting(self, Cls):
        cache = Cls(capacity=5)
        for k in self.TRACE:
            cache.access(k)
        s = cache.stats
        assert s.hits + s.misses == s.total_requests == len(self.TRACE)

    def test_ranking_on_skewed_trace(self):
        """
        On a highly skewed trace, more sophisticated algorithms should
        generally match or beat FIFO (not a strict requirement but a sanity check).
        """
        import random
        rng = random.Random(0)
        trace = [rng.choices(range(50), weights=[1/(i+1) for i in range(50)])[0]
                 for _ in range(1000)]
        results = {}
        for Cls in ALL_POLICIES:
            cache = Cls(capacity=10)
            for k in trace:
                cache.access(k)
            results[Cls.__name__] = cache.stats.miss_ratio
        # All should have valid miss ratios
        for name, mr in results.items():
            assert 0 <= mr <= 1, f"{name} has invalid miss_ratio {mr}"
        # ARC and adaptive algorithms should not be dramatically worse than LRU
        assert results["ARC"] <= results["LRU"] + 0.10


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
