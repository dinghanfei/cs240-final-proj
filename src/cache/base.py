"""Abstract base class and stats for cache eviction policies."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass
class CacheStats:
    """Tracks both object-level and byte-level hit/miss accounting."""
    hits: int = 0
    misses: int = 0
    byte_hits: int = 0
    byte_misses: int = 0
    evictions: int = 0
    total_requests: int = 0

    @property
    def miss_ratio(self) -> float:
        return self.misses / self.total_requests if self.total_requests else 0.0

    @property
    def hit_ratio(self) -> float:
        return self.hits / self.total_requests if self.total_requests else 0.0

    @property
    def byte_miss_ratio(self) -> float:
        total = self.byte_hits + self.byte_misses
        return self.byte_misses / total if total else 0.0

    @property
    def byte_hit_ratio(self) -> float:
        return 1.0 - self.byte_miss_ratio

    def reset(self):
        self.hits = 0
        self.misses = 0
        self.byte_hits = 0
        self.byte_misses = 0
        self.evictions = 0
        self.total_requests = 0


class CachePolicy(ABC):
    """
    Common interface for all cache eviction policies.

    Policies operate in unit-size mode by default (each object = 1 slot).
    obj_size is used only for byte-level accounting in CacheStats.
    """

    def __init__(self, capacity: int):
        if capacity <= 0:
            raise ValueError("Cache capacity must be positive")
        self.capacity = capacity
        self.stats = CacheStats()

    def access(self, key: Any, obj_size: int = 1) -> bool:
        """
        Process a single cache request.

        Parameters
        ----------
        key      : object identifier
        obj_size : object size in bytes (used for byte miss ratio; default 1)

        Returns True on cache hit, False on miss.
        """
        self.stats.total_requests += 1
        hit = self._access(key)
        if hit:
            self.stats.hits += 1
            self.stats.byte_hits += obj_size
        else:
            self.stats.misses += 1
            self.stats.byte_misses += obj_size
        return hit

    @abstractmethod
    def _access(self, key: Any) -> bool:
        """Policy-specific access logic. Returns True on hit."""

    @abstractmethod
    def __len__(self) -> int:
        """Number of objects currently in the cache."""

    @property
    def name(self) -> str:
        return self.__class__.__name__

    def reset_stats(self):
        self.stats.reset()
