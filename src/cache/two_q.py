"""
2Q cache eviction algorithm.
Theodore Johnson & Dennis Shasha, VLDB 1994.

2Q is S3-FIFO's direct conceptual ancestor. It splits cached objects into
two queues based on access frequency:

  A1in  — incoming FIFO queue for first-time (cold) accesses
  Am    — main LRU queue for objects accessed at least twice

Additionally, a ghost FIFO queue (A1out) tracks recently evicted A1in keys
so that objects that were evicted from A1in but are requested again can be
inserted directly into Am (skip-promotion path).

Eviction rule
-------------
  If |A1in| > K_in (target A1in size, default capacity//4):
      evict LRU of A1in  (= FIFO front of A1in)
  else:
      evict LRU of Am

This simple two-tier structure captures the "filter one-hit wonders"
intuition that S3-FIFO later refines with:
  - FIFO main queue (instead of LRU)
  - ghost metadata for the main queue as well
  - a capped frequency counter (max 3) instead of a boolean access flag

Parameters
----------
k_in  : target size for A1in  (default capacity // 4)
k_out : capacity of A1out ghost queue (default capacity // 2)
"""

from collections import OrderedDict, deque
from typing import Any
from .base import CachePolicy


class TwoQ(CachePolicy):
    """
    2Q eviction (Johnson & Shasha 1994).
    O(1) per request; ghost queue A1out stores up to k_out keys.
    """

    def __init__(self, capacity: int, k_in: int = None, k_out: int = None):
        super().__init__(capacity)
        self.k_in  = k_in  if k_in  is not None else max(1, capacity // 4)
        self.k_out = k_out if k_out is not None else max(1, capacity // 2)

        self._A1in:  deque           = deque()          # FIFO, new objects
        self._Am:    OrderedDict     = OrderedDict()    # LRU, frequent objects
        self._A1out: deque           = deque()          # ghost FIFO

        self._in_A1in:  set = set()
        self._in_Am:    set = set()
        self._in_A1out: set = set()

    # ── eviction helpers ──────────────────────────────────────────────────

    def _evict_one(self):
        if len(self._A1in) > self.k_in:
            # A1in is over target: evict its oldest (FIFO front)
            victim = self._A1in.popleft()
            self._in_A1in.discard(victim)
            # Add to A1out ghost
            self._in_A1out.add(victim)
            self._A1out.append(victim)
            if len(self._A1out) > self.k_out:
                old = self._A1out.popleft()
                self._in_A1out.discard(old)
        elif self._Am:
            # Evict LRU of Am
            victim, _ = self._Am.popitem(last=False)
            self._in_Am.discard(victim)
        elif self._A1in:
            # Fallback: evict from A1in even if under target
            victim = self._A1in.popleft()
            self._in_A1in.discard(victim)
        else:
            return
        self.stats.evictions += 1

    # ── CachePolicy interface ─────────────────────────────────────────────

    def _access(self, key: Any) -> bool:
        # Hit in Am
        if key in self._in_Am:
            self._Am.move_to_end(key)    # refresh recency in Am
            return True

        # Hit in A1in
        if key in self._in_A1in:
            # Stay in A1in (no promotion yet — requires eviction event)
            return True

        # Miss
        total = len(self._A1in) + len(self._in_Am)
        if total >= self.capacity:
            self._evict_one()

        if key in self._in_A1out:
            # Was in ghost: skip A1in, insert directly into Am
            self._in_A1out.discard(key)
            self._Am[key] = None
            self._in_Am.add(key)
        else:
            # Cold miss: insert into A1in (FIFO)
            self._A1in.append(key)
            self._in_A1in.add(key)

        return False

    def __len__(self) -> int:
        return len(self._A1in) + len(self._in_Am)
