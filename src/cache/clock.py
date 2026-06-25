"""
Clock (Second-Chance) cache eviction algorithm.

Clock is a practical O(1) approximation of LRU. It maintains a circular
list of cached objects and a sweeping hand pointer. Each object has a
single reference bit.

  On hit  → set reference bit = 1 (no structural reorder, unlike LRU)
  On miss → advance the hand, clearing bits as it goes, until it finds
             an object with bit = 0; evict that object.

Relationship to other algorithms
---------------------------------
Clock is a direct predecessor of SIEVE. Key difference:
  - Clock inserts new objects where the hand currently sits (ring position)
  - SIEVE always inserts new objects at the head (newest end), putting them
    *farthest* from the hand; this gives new objects more time before the
    hand reaches them, reducing early eviction of objects that will be
    accessed again soon.

The SIEVE paper (NSDI 2024, §3) discusses exactly this difference and shows
that SIEVE's head-insertion strategy is what lifts its miss ratio below Clock.

Hardware relevance: Clock is directly implementable in hardware — the
reference bit maps to the "dirty/valid" bit already present in cache lines,
and the hand maps to a simple circular counter.
"""

from collections import deque
from typing import Any
from .base import CachePolicy


class Clock(CachePolicy):
    """
    Clock (Second-Chance) eviction.
    O(1) amortized per request; O(1) metadata per object (1 reference bit).
    """

    def __init__(self, capacity: int):
        super().__init__(capacity)
        self._ref: dict[Any, int] = {}   # key → reference bit (0 or 1)
        self._ring: deque = deque()       # circular order (front = hand target)

    def _evict(self):
        """Advance the hand until an object with ref=0 is found; evict it."""
        while True:
            key = self._ring[0]
            if self._ref[key] == 0:
                self._ring.popleft()
                del self._ref[key]
                self.stats.evictions += 1
                return
            # Second chance: clear bit and move to back of ring
            self._ref[key] = 0
            self._ring.rotate(-1)

    def _access(self, key: Any) -> bool:
        if key in self._ref:
            self._ref[key] = 1       # hit: set reference bit
            return True
        if len(self._ref) >= self.capacity:
            self._evict()
        # Insert new object with ref = 1 at the back of the ring
        # (The hand sits at the front; inserting at the back gives the
        # new object a full sweep before it can be evicted.)
        self._ref[key] = 1
        self._ring.append(key)
        return False

    def __len__(self) -> int:
        return len(self._ref)
