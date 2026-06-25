"""
Adaptive S3-FIFO — our novel extension to the S3-FIFO algorithm.

The original S3-FIFO (Yang et al., SOSP 2023) uses a fixed small_ratio = 0.1
and notes in §6 that performance is sensitive to this value.  This adaptive
variant dynamically tunes small_ratio using the *ghost hit rate* (GHR) as the
feedback signal.

Design
------
GHR = ghost_hits / (ghost_hits + cold_misses) over a sliding window of
`adapt_interval` misses.

  GHR > high_threshold  →  Main evicts objects that are soon re-requested
                            → Main needs more space → SHRINK Small by adapt_step
  Otherwise             →  Hold (no change)

Adaptation is one-directional: Small only shrinks, down to min_ratio.  The
starting point (initial_ratio = 0.15) is intentionally set above S3-FIFO's
fixed 0.10.  On any workload where 0.10 is near-optimal, GHR falls below the
threshold and the ratio descends toward 0.10 via the shrink rule.  On workloads
where Main genuinely needs more capacity, GHR stays elevated and the ratio
continues toward min_ratio.

Why GHR is better than OHR
---------------------------
OHR (one-hit-wonder rate in Small) reflects the inherent skew of the workload.
For Zipf traces, OHR is always 60-80% regardless of ratio, so OHR-based
adaptation fires continuously in one direction, eventually shrinking Main to
≈60% of capacity and worsening miss ratio.

GHR instead measures a *consequence* of the current ratio: how often are
evicted objects being re-requested?  A high GHR is a direct symptom that Main
is undersized.

Warmup guard
------------
We skip the first `warmup_interval` total misses before beginning to adapt.
During warmup the ghost queue is still filling and GHR is artificially low,
which would otherwise trigger spurious Small-growth.

Fixed ghost cap
---------------
ghost_cap is anchored to the initial main capacity and does NOT change with
main_cap.  Shrinking the ghost queue when Small grows would evict eviction
history precisely when we need it most.

History
-------
We record (step, small_ratio, ghost_hit_rate) at each adaptation step so the
caller can plot the adaptation trajectory.
"""

from .s3fifo import S3FIFO


class AdaptiveS3FIFO(S3FIFO):
    """
    S3-FIFO with GHR-driven online adaptation of the small-queue size ratio.

    Parameters
    ----------
    capacity         : total number of cached objects (unit-size model)
    initial_ratio    : starting small_ratio (default 0.15, above paper's 0.10)
    min_ratio        : lower bound on small_ratio
    high_threshold   : GHR above which we shrink Small (grow Main)
    adapt_interval   : number of misses between adaptation steps
    adapt_step       : magnitude of each small_ratio decrease
    warmup_interval  : misses to skip before adapting (ghost queue fill time)
    """

    def __init__(
        self,
        capacity:        int,
        initial_ratio:   float = 0.15,
        min_ratio:       float = 0.03,
        high_threshold:  float = 0.20,
        adapt_interval:  int   = 300,
        adapt_step:      float = 0.01,
        warmup_interval: int   = 1000,
    ):
        super().__init__(capacity, small_ratio=initial_ratio)
        self.small_ratio     = initial_ratio
        self.min_ratio       = min_ratio
        self.high_threshold  = high_threshold
        self.adapt_interval  = adapt_interval
        self.adapt_step      = adapt_step
        self.warmup_interval = warmup_interval
        # Ghost cap is fixed at the initial main capacity.
        self._fixed_ghost_cap = self.ghost_cap

        # Counters
        self._w_ghost_hits:  int = 0
        self._w_cold_misses: int = 0
        self._total_misses:  int = 0

        # History: list of (step, small_ratio, ghost_hit_rate)
        self.adaptation_log: list[tuple[int, float, float]] = []
        self._adapt_step_count = 0

    @property
    def name(self) -> str:
        return "AdaptS3FIFO"

    def _access(self, key) -> bool:
        if key in self._in_small:
            self._freq[key] = min(3, self._freq.get(key, 0) + 1)
            return True
        if key in self._in_main:
            self._freq[key] = min(3, self._freq.get(key, 0) + 1)
            return True

        # Miss
        self._total_misses += 1
        if key in self._in_ghost:
            self._in_ghost.discard(key)
            self._insert_main(key, 0)
            self._w_ghost_hits += 1
        else:
            while len(self._in_small) >= self.small_cap:
                self._evict_small()
            self._small.append(key)
            self._in_small.add(key)
            self._freq[key] = 0
            self._w_cold_misses += 1

        window = self._w_ghost_hits + self._w_cold_misses
        if (self._total_misses > self.warmup_interval
                and window >= self.adapt_interval):
            self._adapt()
        return False

    def _adapt(self):
        total = self._w_ghost_hits + self._w_cold_misses
        ghr = self._w_ghost_hits / total
        self._adapt_step_count += 1

        if ghr > self.high_threshold:
            # Main evicts objects that are soon re-requested → give Main more space
            new_ratio = max(self.min_ratio, self.small_ratio - self.adapt_step)
        else:
            new_ratio = self.small_ratio   # hold

        self.small_ratio = new_ratio
        self.small_cap   = max(1, int(self.capacity * new_ratio))
        self.main_cap    = self.capacity - self.small_cap
        self.ghost_cap   = self._fixed_ghost_cap   # intentionally fixed

        self.adaptation_log.append((self._adapt_step_count, new_ratio, ghr))
        self._w_ghost_hits  = 0
        self._w_cold_misses = 0

    def ratio_history(self) -> list[float]:
        """Sequence of small_ratio values at each adaptation step."""
        return [s for _, s, _ in self.adaptation_log]

    def ghost_hit_rate_history(self) -> list[float]:
        """Observed ghost hit rate at each adaptation step."""
        return [r for _, _, r in self.adaptation_log]
