"""
Simulator runner: execute one or more policies against a trace and
collect miss-ratio / throughput / byte-miss-ratio metrics.

Cache-size sweep follows S3-FIFO / SIEVE evaluation methodology:
  sizes expressed as fractions of the working-set size (# unique objects).
  Default fractions: [0.001, 0.003, 0.01, 0.03, 0.1, 0.3]
"""

import time
from dataclasses import dataclass, field
from typing import Any, Type

from src.cache.base import CachePolicy
from src.trace.reader import Request, trace_stats

# Default WSS fractions used in the S3-FIFO and SIEVE papers
DEFAULT_WSS_FRACTIONS = [0.001, 0.003, 0.01, 0.03, 0.1, 0.3]


@dataclass
class RunResult:
    policy_name:    str
    capacity:       int           # cache capacity (# objects, unit-size model)
    wss_fraction:   float         # capacity / n_unique_obj
    n_requests:     int
    hits:           int
    misses:         int
    evictions:      int
    miss_ratio:     float
    byte_miss_ratio: float
    elapsed_sec:    float
    throughput_rps: float         # requests per second
    ns_per_request: float


def run_single(
    policy: CachePolicy,
    requests: list[Request],
    warmup: int = 0,
    ignore_obj_size: bool = False,
) -> RunResult:
    """
    Run policy against a pre-loaded trace.

    Parameters
    ----------
    policy          : a freshly constructed CachePolicy instance
    requests        : list of Request objects (from trace loader)
    warmup          : number of leading requests to exclude from stats
    ignore_obj_size : if True, treat every object as size 1 (unit-size model)
    """
    stats = trace_stats(requests)
    n_unique = stats["n_unique_obj"]
    cap = policy.capacity

    # Warmup
    for r in requests[:warmup]:
        size = 1 if ignore_obj_size else r.obj_size
        policy.access(r.obj_id, size)
    policy.reset_stats()

    # Measurement
    t0 = time.perf_counter()
    for r in requests[warmup:]:
        size = 1 if ignore_obj_size else r.obj_size
        policy.access(r.obj_id, size)
    elapsed = time.perf_counter() - t0

    s = policy.stats
    n = s.total_requests
    rps = n / elapsed if elapsed > 0 else float("inf")

    return RunResult(
        policy_name=policy.name,
        capacity=cap,
        wss_fraction=cap / n_unique if n_unique else 0.0,
        n_requests=n,
        hits=s.hits,
        misses=s.misses,
        evictions=s.evictions,
        miss_ratio=s.miss_ratio,
        byte_miss_ratio=s.byte_miss_ratio,
        elapsed_sec=elapsed,
        throughput_rps=rps,
        ns_per_request=(elapsed * 1e9 / n) if n > 0 else 0.0,
    )


def run_all_policies(
    policy_specs: list[tuple[Type[CachePolicy], dict]],
    requests:     list[Request],
    capacity:     int,
    warmup:       int  = 0,
    ignore_obj_size: bool = False,
    verbose:      bool = True,
) -> list[RunResult]:
    """Run multiple policies at a fixed capacity and return results."""
    results = []
    for cls, kwargs in policy_specs:
        policy = cls(capacity=capacity, **kwargs)
        r = run_single(policy, requests, warmup=warmup, ignore_obj_size=ignore_obj_size)
        results.append(r)
        if verbose:
            _print_result(r)
    return results


def sweep_wss_fractions(
    policy_specs:    list[tuple[Type[CachePolicy], dict]],
    requests:        list[Request],
    fractions:       list[float] = DEFAULT_WSS_FRACTIONS,
    warmup:          int  = 0,
    ignore_obj_size: bool = True,
    verbose:         bool = True,
) -> dict[str, list[RunResult]]:
    """
    Sweep cache sizes as fractions of the working-set size.
    Returns {policy_name: [RunResult per fraction]}.

    This matches the evaluation methodology in the S3-FIFO and SIEVE papers.
    """
    stats    = trace_stats(requests)
    n_unique = stats["n_unique_obj"]

    aggregated: dict[str, list[RunResult]] = {}
    for frac in fractions:
        cap = max(1, int(n_unique * frac))
        if verbose:
            print(f"\n--- WSS fraction={frac:.3f}  capacity={cap:,}  unique={n_unique:,} ---")
        results = run_all_policies(
            policy_specs, requests, cap, warmup, ignore_obj_size, verbose
        )
        for r in results:
            aggregated.setdefault(r.policy_name, []).append(r)
    return aggregated


def sweep_absolute(
    policy_specs: list[tuple[Type[CachePolicy], dict]],
    requests:     list[Request],
    capacities:   list[int],
    warmup:       int  = 0,
    ignore_obj_size: bool = True,
    verbose:      bool = True,
) -> dict[str, list[RunResult]]:
    """Sweep absolute cache sizes (alternative to WSS fractions)."""
    aggregated: dict[str, list[RunResult]] = {}
    for cap in capacities:
        if verbose:
            print(f"\n--- capacity={cap:,} ---")
        results = run_all_policies(
            policy_specs, requests, cap, warmup, ignore_obj_size, verbose
        )
        for r in results:
            aggregated.setdefault(r.policy_name, []).append(r)
    return aggregated


# ── formatting ────────────────────────────────────────────────────────────

def _print_result(r: RunResult):
    print(
        f"  {r.policy_name:<10} "
        f"miss={r.miss_ratio:.4f}  "
        f"byte_miss={r.byte_miss_ratio:.4f}  "
        f"{r.throughput_rps:>9,.0f} req/s  "
        f"{r.ns_per_request:>7.1f} ns/req"
    )


def print_table(results_by_policy: dict[str, list[RunResult]], fractions: list[float]):
    """Pretty-print a miss-ratio table (policies × cache sizes)."""
    names = list(results_by_policy.keys())
    header = f"{'Policy':<12}" + "".join(f"{f:>9.3f}" for f in fractions)
    print(header)
    print("-" * len(header))
    for name in names:
        row = f"{name:<12}"
        for r in results_by_policy[name]:
            row += f"{r.miss_ratio:>9.4f}"
        print(row)
