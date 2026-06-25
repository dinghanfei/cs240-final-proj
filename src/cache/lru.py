"""LRU cache eviction policy."""

from collections import OrderedDict
from typing import Any
from .base import CachePolicy


class LRU(CachePolicy):
    """
    Least-Recently-Used eviction.
    Local signal: recency. Updates position on every hit.
    O(1) per request via OrderedDict (hash table + doubly-linked list).
    """

    def __init__(self, capacity: int):
        super().__init__(capacity)
        self._cache: OrderedDict = OrderedDict()

    def _access(self, key: Any) -> bool:
        if key in self._cache:
            self._cache.move_to_end(key)
            return True
        if len(self._cache) >= self.capacity:
            self._cache.popitem(last=False)
            self.stats.evictions += 1
        self._cache[key] = None
        return False

    def __len__(self) -> int:
        return len(self._cache)
