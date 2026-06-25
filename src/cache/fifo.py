"""FIFO cache eviction policy."""

from collections import deque
from typing import Any
from .base import CachePolicy


class FIFO(CachePolicy):
    """
    First-In-First-Out eviction.
    Local signal: insertion order. No metadata update on hits.
    O(1) per request: hash set for membership + deque for order.
    """

    def __init__(self, capacity: int):
        super().__init__(capacity)
        self._queue: deque = deque()
        self._cache: set = set()

    def _access(self, key: Any) -> bool:
        if key in self._cache:
            return True
        if len(self._cache) >= self.capacity:
            evicted = self._queue.popleft()
            self._cache.discard(evicted)
            self.stats.evictions += 1
        self._cache.add(key)
        self._queue.append(key)
        return False

    def __len__(self) -> int:
        return len(self._cache)
