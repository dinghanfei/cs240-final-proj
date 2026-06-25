"""
Thread-safe cache wrappers with fine-grained locking.

Locking strategy matches the paper's design rationale:

  LRU      — lock on EVERY access (hit reorders the list → must hold lock)
  FIFO     — lock on miss only (hit is a no-op; set lookup is GIL-safe)
  SIEVE    — lock on miss only; hit just sets node.visited = True (one write)
  S3-FIFO  — lock on miss only; hit increments a capped counter (one dict write)

This makes FIFO/SIEVE/S3-FIFO far less contended under concurrency because
their hot (hit) path runs without the coarse lock. LRU degrades under load
because every thread — even for cache hits — must serialise through the lock.

This is the key insight behind the 6× throughput claim in the S3-FIFO paper
(Fig. 13 in the SOSP 2023 version): the advantage is not raw speed but
lock-contention scalability across many threads.
"""

import threading
from typing import Any

from .base import CachePolicy, CacheStats
from .fifo import FIFO
from .lru import LRU
from .sieve import SIEVE, _Node
from .s3fifo import S3FIFO


# ── base concurrent wrapper ───────────────────────────────────────────────

class _ConcurrentBase:
    """Common stats + lock plumbing."""

    def __init__(self):
        self._lock = threading.Lock()
        self.stats = CacheStats()
        # Profiling: cumulative nanoseconds held in lock per hit / miss path
        self._lock_ns_hit:  float = 0.0
        self._lock_ns_miss: float = 0.0
        self._lock_count_hit:  int = 0
        self._lock_count_miss: int = 0

    @property
    def name(self) -> str:
        return self.__class__.__name__

    def reset_stats(self):
        self.stats.reset()
        self._lock_ns_hit  = 0.0
        self._lock_ns_miss = 0.0
        self._lock_count_hit  = 0
        self._lock_count_miss = 0

    @property
    def avg_lock_ns_hit(self) -> float:
        return self._lock_ns_hit  / self._lock_count_hit  if self._lock_count_hit  else 0.0

    @property
    def avg_lock_ns_miss(self) -> float:
        return self._lock_ns_miss / self._lock_count_miss if self._lock_count_miss else 0.0


# ── LRU: lock on every access ─────────────────────────────────────────────

class ConcurrentLRU(_ConcurrentBase):
    """
    Thread-safe LRU.
    The lock must be held for the entire access (including hits) because
    move_to_end() modifies the OrderedDict structure.
    """

    def __init__(self, capacity: int):
        super().__init__()
        self._inner = LRU(capacity)
        self.capacity = capacity

    def access(self, key: Any, obj_size: int = 1) -> bool:
        import time
        t0 = time.perf_counter_ns()
        with self._lock:                         # ← lock held for entire op
            hit = self._inner._access(key)
            dt = time.perf_counter_ns() - t0
        self.stats.total_requests += 1
        if hit:
            self.stats.hits += 1
            self.stats.byte_hits += obj_size
            self._lock_ns_hit  += dt
            self._lock_count_hit += 1
        else:
            self.stats.misses += 1
            self.stats.byte_misses += obj_size
            self._lock_ns_miss += dt
            self._lock_count_miss += 1
        return hit

    def __len__(self) -> int:
        return len(self._inner)


# ── FIFO: lock only on miss ────────────────────────────────────────────────

class ConcurrentFIFO(_ConcurrentBase):
    """
    Thread-safe FIFO.
    Hits require no lock: FIFO never modifies metadata on a hit.
    The set lookup `key in self._cache` is GIL-safe in CPython.
    """

    def __init__(self, capacity: int):
        super().__init__()
        self._inner = FIFO(capacity)
        self.capacity = capacity

    def access(self, key: Any, obj_size: int = 1) -> bool:
        import time
        # Fast-path: hit check without lock
        if key in self._inner._cache:
            self.stats.total_requests += 1
            self.stats.hits += 1
            self.stats.byte_hits += obj_size
            return True

        # Miss: lock required for insertion / eviction
        t0 = time.perf_counter_ns()
        with self._lock:
            # Double-check (another thread may have inserted this key)
            if key in self._inner._cache:
                dt = time.perf_counter_ns() - t0
                self.stats.total_requests += 1
                self.stats.hits += 1
                self.stats.byte_hits += obj_size
                self._lock_ns_hit  += dt
                self._lock_count_hit += 1
                return True
            hit = self._inner._access(key)   # always False here
            dt = time.perf_counter_ns() - t0
        self.stats.total_requests += 1
        self.stats.misses += 1
        self.stats.byte_misses += obj_size
        self._lock_ns_miss += dt
        self._lock_count_miss += 1
        return False

    def __len__(self) -> int:
        return len(self._inner)


# ── SIEVE: lock only on miss ──────────────────────────────────────────────

class ConcurrentSIEVE(_ConcurrentBase):
    """
    Thread-safe SIEVE.
    Hit path: only sets node.visited = True — a single attribute write,
    which is atomic under CPython's GIL (single STORE_ATTR bytecode).
    No coarse lock needed for hits.
    """

    def __init__(self, capacity: int):
        super().__init__()
        self._inner = SIEVE(capacity)
        self.capacity = capacity

    def access(self, key: Any, obj_size: int = 1) -> bool:
        import time
        node = self._inner._map.get(key)
        if node is not None:
            node.visited = True              # atomic under GIL — no lock needed
            self.stats.total_requests += 1
            self.stats.hits += 1
            self.stats.byte_hits += obj_size
            return True

        # Miss: lock for insertion / eviction
        t0 = time.perf_counter_ns()
        with self._lock:
            # Re-check after acquiring lock
            node = self._inner._map.get(key)
            if node is not None:
                node.visited = True
                dt = time.perf_counter_ns() - t0
                self.stats.total_requests += 1
                self.stats.hits += 1
                self.stats.byte_hits += obj_size
                self._lock_ns_hit  += dt
                self._lock_count_hit += 1
                return True
            hit = self._inner._access(key)   # always False here
            dt = time.perf_counter_ns() - t0
        self.stats.total_requests += 1
        self.stats.misses += 1
        self.stats.byte_misses += obj_size
        self._lock_ns_miss += dt
        self._lock_count_miss += 1
        return False

    def __len__(self) -> int:
        return len(self._inner)


# ── S3-FIFO: lock only on miss ────────────────────────────────────────────

class ConcurrentS3FIFO(_ConcurrentBase):
    """
    Thread-safe S3-FIFO.
    Hit path: only increments a capped frequency counter.
    dict[key] = min(3, val+1) is effectively atomic under CPython's GIL
    (BINARY_SUBSCR + BINARY_OP + STORE_SUBSCR are protected).
    """

    def __init__(self, capacity: int, small_ratio: float = 0.1):
        super().__init__()
        self._inner = S3FIFO(capacity, small_ratio=small_ratio)
        self.capacity = capacity

    def access(self, key: Any, obj_size: int = 1) -> bool:
        import time
        inner = self._inner
        if key in inner._in_small or key in inner._in_main:
            # Hit — no structural change; just bump freq
            inner._freq[key] = min(3, inner._freq.get(key, 0) + 1)
            self.stats.total_requests += 1
            self.stats.hits += 1
            self.stats.byte_hits += obj_size
            return True

        # Miss: lock for insertion / ghost-queue handling / eviction
        t0 = time.perf_counter_ns()
        with self._lock:
            # Re-check
            if key in inner._in_small or key in inner._in_main:
                inner._freq[key] = min(3, inner._freq.get(key, 0) + 1)
                dt = time.perf_counter_ns() - t0
                self.stats.total_requests += 1
                self.stats.hits += 1
                self.stats.byte_hits += obj_size
                self._lock_ns_hit  += dt
                self._lock_count_hit += 1
                return True
            hit = inner._access(key)         # always False here
            dt = time.perf_counter_ns() - t0
        self.stats.total_requests += 1
        self.stats.misses += 1
        self.stats.byte_misses += obj_size
        self._lock_ns_miss += dt
        self._lock_count_miss += 1
        return False

    def __len__(self) -> int:
        return len(self._inner)


# ── registry ──────────────────────────────────────────────────────────────

CONCURRENT_POLICIES = {
    "fifo":   (ConcurrentFIFO,   {}),
    "lru":    (ConcurrentLRU,    {}),
    "sieve":  (ConcurrentSIEVE,  {}),
    "s3fifo": (ConcurrentS3FIFO, {"small_ratio": 0.1}),
}
