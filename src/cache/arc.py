"""
ARC (Adaptive Replacement Cache) eviction algorithm.
Nimrod Megiddo & Dharmendra Modha, FAST 2003.

ARC maintains four LRU lists:
  T1 — objects seen exactly once recently      (recency list)
  T2 — objects seen at least twice recently    (frequency list)
  B1 — ghost of recently evicted T1 objects   (keys only, no data)
  B2 — ghost of recently evicted T2 objects   (keys only, no data)

A learned parameter p (0 ≤ p ≤ c) controls the target size of T1.
  B1 hit → workload favors recency  → increase p  (grow T1)
  B2 hit → workload favors frequency → decrease p  (grow T2)

Cache invariants
----------------
  |T1| + |T2| = c  (when cache is full)
  |T1| + |B1| ≤ c
  |T2| + |B2| ≤ c
  |T1| + |T2| + |B1| + |B2| ≤ 2c

The REPLACE subroutine evicts the LRU of T1 or T2 depending on
whether |T1| > p (favour T2 growth) or not.

ARC is self-tuning and avoids the static recency/frequency split of 2Q.
It appears as a key comparison point in the S3-FIFO paper (SOSP 2023).
"""

from collections import OrderedDict
from typing import Any
from .base import CachePolicy


class ARC(CachePolicy):
    """
    Adaptive Replacement Cache (ARC).
    O(1) per request; O(c) ghost metadata (up to 2× the cache size).
    """

    def __init__(self, capacity: int):
        super().__init__(capacity)
        self._p = 0                         # target size for T1 (learned)
        self._T1: OrderedDict = OrderedDict()  # recency list  (MRU at end)
        self._T2: OrderedDict = OrderedDict()  # frequency list (MRU at end)
        self._B1: OrderedDict = OrderedDict()  # ghost of T1
        self._B2: OrderedDict = OrderedDict()  # ghost of T2

    # ── helpers ───────────────────────────────────────────────────────────

    def _replace(self, prefer_b2: bool = False):
        """
        Evict one object from T1 or T2 and move it to the corresponding
        ghost list (B1 or B2).
        """
        t1_len = len(self._T1)
        if t1_len > 0 and (t1_len > self._p or
                           (prefer_b2 and t1_len == self._p)):
            # Evict LRU of T1 → ghost B1
            victim, _ = self._T1.popitem(last=False)
            self._B1[victim] = None
            self.stats.evictions += 1
        elif len(self._T2) > 0:
            # Evict LRU of T2 → ghost B2
            victim, _ = self._T2.popitem(last=False)
            self._B2[victim] = None
            self.stats.evictions += 1
        elif len(self._T1) > 0:
            # T2 was empty fallback
            victim, _ = self._T1.popitem(last=False)
            self._B1[victim] = None
            self.stats.evictions += 1

    def _trim_ghost(self):
        """Keep total directory size ≤ 2c."""
        while len(self._T1) + len(self._T2) + len(self._B1) + len(self._B2) > 2 * self.capacity:
            if len(self._B2) > 0:
                self._B2.popitem(last=False)
            elif len(self._B1) > 0:
                self._B1.popitem(last=False)

    # ── CachePolicy interface ─────────────────────────────────────────────

    def _access(self, key: Any) -> bool:
        c = self.capacity

        # ── Case 1: Cache hit in T1 or T2 ─────────────────────────────
        if key in self._T1:
            del self._T1[key]
            self._T2[key] = None     # promote to T2 (frequency list), MRU
            return True

        if key in self._T2:
            self._T2.move_to_end(key)  # refresh in T2
            return True

        # ── Cache miss ──────────────────────────────────────────────────

        # Case 2: Ghost hit in B1 → adapt p upward (workload is recency-heavy)
        if key in self._B1:
            delta = max(1, len(self._B2) // max(1, len(self._B1)))
            self._p = min(c, self._p + delta)
            if len(self._T1) + len(self._T2) >= c:
                self._replace(prefer_b2=False)
            del self._B1[key]
            self._T2[key] = None      # insert at MRU of T2
            self._trim_ghost()
            return False

        # Case 3: Ghost hit in B2 → adapt p downward (frequency-heavy)
        if key in self._B2:
            delta = max(1, len(self._B1) // max(1, len(self._B2)))
            self._p = max(0, self._p - delta)
            if len(self._T1) + len(self._T2) >= c:
                self._replace(prefer_b2=True)
            del self._B2[key]
            self._T2[key] = None      # insert at MRU of T2
            self._trim_ghost()
            return False

        # Case 4: Complete miss (not in cache, not in any ghost)
        t1_b1 = len(self._T1) + len(self._B1)
        total  = t1_b1 + len(self._T2) + len(self._B2)

        if t1_b1 == c:
            # B1 is full: delete LRU of B1 to make room
            if len(self._T1) < c:
                if self._B1:
                    self._B1.popitem(last=False)
                if len(self._T1) + len(self._T2) >= c:
                    self._replace()
            else:
                # T1 alone fills the cache
                if self._T1:
                    victim, _ = self._T1.popitem(last=False)
                    self.stats.evictions += 1
        elif t1_b1 < c and total >= c:
            if total == 2 * c:
                if self._B2:
                    self._B2.popitem(last=False)
            if len(self._T1) + len(self._T2) >= c:
                self._replace()
        elif len(self._T1) + len(self._T2) >= c:
            self._replace()

        self._T1[key] = None    # insert new object at MRU of T1
        self._trim_ghost()
        return False

    def __len__(self) -> int:
        return len(self._T1) + len(self._T2)
