"""S3-FIFO cache eviction policy (Yang et al., SOSP 2023)."""

from collections import deque
from typing import Any
from .base import CachePolicy


class S3FIFO(CachePolicy):
    """
    S3-FIFO: three FIFO queues — Small, Main, Ghost.

    Queue roles
    -----------
    Small (S)  — capacity * small_ratio slots.
                 All new (cold) objects enter here.
    Main  (M)  — remaining capacity.
                 Objects with freq > 0 when evicted from Small are promoted.
    Ghost (G)  — tracks keys of recently evicted cold objects (no data).
                 Size = main capacity. Ghost hit → insert into Main directly.

    Frequency counter
    -----------------
    Capped at 3 (2 bits). Incremented on any cache hit (Small or Main).
    Reset to 0 on promotion or Main re-insertion.

    Eviction rules
    --------------
    From Small: if freq > 0 → promote to Main; else → discard + add to Ghost.
    From Main : if freq > 0 → re-insert at tail (second chance, freq reset);
                else → evict.

    O(1) amortized per request.
    Metadata: 2-bit counter per cached object, presence bit per ghost key.
    """

    def __init__(self, capacity: int, small_ratio: float = 0.1):
        super().__init__(capacity)
        self.small_cap = max(1, int(capacity * small_ratio))
        self.main_cap  = capacity - self.small_cap
        self.ghost_cap = self.main_cap

        self._small: deque = deque()
        self._main:  deque = deque()
        self._ghost: deque = deque()

        self._in_small: set = set()
        self._in_main:  set = set()
        self._in_ghost: set = set()

        self._freq: dict[Any, int] = {}

    # ── internal helpers ──────────────────────────────────────────────────

    def _evict_small(self):
        victim = self._small.popleft()
        self._in_small.discard(victim)
        f = self._freq.pop(victim, 0)
        self.stats.evictions += 1
        if f > 0:
            self._insert_main(victim, 0)
        else:
            self._insert_ghost(victim)

    def _evict_main(self):
        """Evict objects from Main until one is permanently removed."""
        while self._main:
            victim = self._main.popleft()
            self._in_main.discard(victim)
            f = self._freq.pop(victim, 0)
            if f > 0:
                # Second chance: re-insert with freq reset
                self._main.append(victim)
                self._in_main.add(victim)
                self._freq[victim] = 0
            else:
                self.stats.evictions += 1
                return

    def _insert_main(self, key: Any, freq: int):
        while len(self._in_main) >= self.main_cap:
            self._evict_main()
        self._main.append(key)
        self._in_main.add(key)
        self._freq[key] = freq

    def _insert_ghost(self, key: Any):
        if len(self._in_ghost) >= self.ghost_cap:
            old = self._ghost.popleft()
            self._in_ghost.discard(old)
        self._ghost.append(key)
        self._in_ghost.add(key)

    # ── CachePolicy interface ─────────────────────────────────────────────

    def _access(self, key: Any) -> bool:
        if key in self._in_small:
            self._freq[key] = min(3, self._freq.get(key, 0) + 1)
            return True

        if key in self._in_main:
            self._freq[key] = min(3, self._freq.get(key, 0) + 1)
            return True

        # Miss
        if key in self._in_ghost:
            # Ghost hit → skip Small, go directly to Main
            self._in_ghost.discard(key)
            self._insert_main(key, 0)
        else:
            # Cold miss → Small
            while len(self._in_small) >= self.small_cap:
                self._evict_small()
            self._small.append(key)
            self._in_small.add(key)
            self._freq[key] = 0
        return False

    def __len__(self) -> int:
        return len(self._in_small) + len(self._in_main)
