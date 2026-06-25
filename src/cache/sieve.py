"""SIEVE cache eviction policy (Yang et al., NSDI 2024)."""

from typing import Any, Optional
from .base import CachePolicy


class _Node:
    __slots__ = ("key", "visited", "prev", "next")

    def __init__(self, key: Any):
        self.key = key
        self.visited: bool = False
        self.prev: Optional["_Node"] = None
        self.next: Optional["_Node"] = None


class SIEVE(CachePolicy):
    """
    SIEVE eviction algorithm.

    On a cache hit  → set the object's visited bit (O(1), no reorder).
    On a cache miss → evict the first unvisited object found by the hand
                      pointer scanning from its current position toward
                      older entries; visited objects get a second chance
                      (bit cleared) and are skipped.

    New insertions go to the head (newest). The hand starts at the tail
    (oldest) and advances toward the head on each eviction scan.

    Amortized O(1) per request; O(1) metadata per object (one bit + 2 ptrs).
    """

    def __init__(self, capacity: int):
        super().__init__(capacity)
        # Doubly-linked list: head.next = newest, tail.prev = oldest
        self._head = _Node(None)
        self._tail = _Node(None)
        self._head.next = self._tail
        self._tail.prev = self._head
        self._map: dict[Any, _Node] = {}
        self._hand: Optional[_Node] = None

    # ── linked-list helpers ───────────────────────────────────────────────

    def _insert_head(self, node: _Node):
        node.next = self._head.next
        node.prev = self._head
        self._head.next.prev = node
        self._head.next = node

    def _remove(self, node: _Node):
        node.prev.next = node.next
        node.next.prev = node.prev
        if self._hand is node:
            prev = node.prev
            self._hand = prev if prev is not self._head else None

    # ── eviction ─────────────────────────────────────────────────────────

    def _evict(self):
        # Initialise hand at the tail (oldest) if not yet set
        if self._hand is None or self._hand is self._head:
            self._hand = self._tail.prev

        scanned = 0
        n = len(self._map)
        while scanned <= n:
            node = self._hand
            if node is None or node is self._head or node is self._tail:
                self._hand = self._tail.prev
                scanned += 1
                continue
            if not node.visited:
                # Evict this node
                prev = node.prev if node.prev is not self._head else None
                self._remove(node)
                del self._map[node.key]
                self.stats.evictions += 1
                self._hand = prev
                return
            # Second chance: clear bit, advance hand toward head
            node.visited = False
            prev = node.prev
            self._hand = prev if prev is not self._head else None
            scanned += 1

    # ── CachePolicy interface ─────────────────────────────────────────────

    def _access(self, key: Any) -> bool:
        if key in self._map:
            self._map[key].visited = True
            return True
        if len(self._map) >= self.capacity:
            self._evict()
        node = _Node(key)
        self._insert_head(node)
        self._map[key] = node
        return False

    def __len__(self) -> int:
        return len(self._map)
