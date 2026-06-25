#!/usr/bin/env python3
"""
Concurrent throughput benchmark — demonstrates the scalability advantage of
FIFO-based policies (S3-FIFO, SIEVE, FIFO) over LRU under multi-threaded load.

Background
----------
The S3-FIFO paper (SOSP 2023, Fig. 13) reports 6× higher throughput than LRU
at 16 threads using a C++ CacheLib benchmark. The key reason is not raw speed
but lock-contention scalability:

  LRU     — lock held on EVERY access (hit rewrites linked-list order)
  SIEVE   — lock held on miss only; hit just flips a bit (no reorder)
  S3-FIFO — lock held on miss only; hit bumps a 2-bit counter
  FIFO    — lock held on miss only; hit is a pure no-op

Python's GIL prevents true CPU-level parallelism for CPU-bound threads.
However, longer critical sections still cause visible contention because:
  - Other threads must spin-wait on threading.Lock even while the GIL is held
  - Longer critical sections → GIL held by one thread for more bytecodes
    → other threads get fewer scheduling windows → lower aggregate throughput

This benchmark measures:
  1. Single-thread baseline throughput for each policy
  2. Throughput at 1, 2, 4, 8, 16 threads (all sharing one cache)
  3. Average time-in-lock per hit vs miss (critical-section profiling)
  4. Throughput normalised to LRU (to reproduce the paper's figure)

Usage
-----
python3 scripts/bench_concurrent.py --trace traces/zipf_alpha1.0.bin \
        --n-requests 500000 --threads 1,2,4,8,16 --wss-frac 0.1

python3 scripts/bench_concurrent.py --synthetic --n-objects 50000 \
        --n-requests 500000 --alpha 1.0 --threads 1,2,4,8,16
"""

import argparse
import os
import sys
import threading
import time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np

from src.cache.concurrent import (
    ConcurrentLRU, ConcurrentFIFO, ConcurrentSIEVE, ConcurrentS3FIFO,
)
from src.trace import gen_zipf, read_oracle_general, trace_stats

# ── policy registry ────────────────────────────────────────────────────────

CONCURRENT_SPECS = [
    (ConcurrentFIFO,   {}, "FIFO",    "#4e79a7"),
    (ConcurrentLRU,    {}, "LRU",     "#f28e2b"),
    (ConcurrentSIEVE,  {}, "SIEVE",   "#59a14f"),
    (ConcurrentS3FIFO, {"small_ratio": 0.1}, "S3-FIFO", "#e15759"),
]

STYLE = {
    "figure.figsize":    (7, 4.5),
    "axes.spines.top":   False,
    "axes.spines.right": False,
    "font.size":         11,
}


# ── worker ────────────────────────────────────────────────────────────────

def _worker(cache, trace_slice, barrier, results, idx):
    """Thread worker: wait at barrier, then replay a slice of the trace."""
    barrier.wait()                          # synchronised start
    t0 = time.perf_counter()
    for key, size in trace_slice:
        cache.access(key, size)
    results[idx] = time.perf_counter() - t0


def benchmark_policy(cls, kwargs, trace_pairs, capacity, n_threads) -> dict:
    """
    Run one policy with n_threads concurrent workers sharing a single cache.
    trace_pairs: list of (obj_id, obj_size) tuples
    Each thread processes an equal slice of trace_pairs.
    """
    cache = cls(capacity=capacity, **kwargs)

    # Warmup: single-threaded, no stats
    warmup_n = min(10_000, len(trace_pairs) // 10)
    for key, size in trace_pairs[:warmup_n]:
        cache.access(key, size)
    cache.reset_stats()

    slices = [
        trace_pairs[i * len(trace_pairs) // n_threads: (i + 1) * len(trace_pairs) // n_threads]
        for i in range(n_threads)
    ]
    results = [0.0] * n_threads
    barrier = threading.Barrier(n_threads)
    threads = [
        threading.Thread(target=_worker, args=(cache, slices[i], barrier, results, i))
        for i in range(n_threads)
    ]

    wall_t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall_elapsed = time.perf_counter() - wall_t0

    total_req = cache.stats.total_requests
    return {
        "throughput_rps": total_req / wall_elapsed if wall_elapsed > 0 else 0,
        "miss_ratio":     cache.stats.miss_ratio,
        "avg_lock_ns_hit":  cache.avg_lock_ns_hit,
        "avg_lock_ns_miss": cache.avg_lock_ns_miss,
        "total_requests": total_req,
        "wall_sec": wall_elapsed,
    }


# ── main benchmark loop ────────────────────────────────────────────────────

def run_benchmark(trace_pairs, n_unique, thread_counts, wss_frac, out_dir):
    capacity = max(1, int(n_unique * wss_frac))
    print(f"\nCapacity = {capacity:,}  ({wss_frac:.0%} of {n_unique:,} unique objects)")

    # Results: {policy_name: {n_threads: result_dict}}
    all_results = {name: {} for _, _, name, _ in CONCURRENT_SPECS}

    for n_threads in thread_counts:
        print(f"\n── {n_threads} thread(s) ──")
        for cls, kw, name, color in CONCURRENT_SPECS:
            r = benchmark_policy(cls, kw, trace_pairs, capacity, n_threads)
            all_results[name][n_threads] = r
            print(
                f"  {name:<10} "
                f"{r['throughput_rps']/1e6:>6.2f} M req/s  "
                f"miss={r['miss_ratio']:.4f}  "
                f"lock_hit={r['avg_lock_ns_hit']:>7.1f} ns  "
                f"lock_miss={r['avg_lock_ns_miss']:>8.1f} ns"
            )

    os.makedirs(out_dir, exist_ok=True)
    _plot_scaling(all_results, thread_counts, out_dir)
    _plot_normalised(all_results, thread_counts, out_dir)
    _plot_lock_profile(all_results, out_dir)
    _print_table(all_results, thread_counts)


# ── plots ──────────────────────────────────────────────────────────────────

def _plot_scaling(all_results, thread_counts, out_dir):
    with plt.style.context(STYLE):
        fig, ax = plt.subplots()
        for cls, kw, name, color in CONCURRENT_SPECS:
            rps = [all_results[name][t]["throughput_rps"] / 1e6 for t in thread_counts]
            ax.plot(thread_counts, rps, marker="o", label=name, color=color, linewidth=2)
        ax.set_xlabel("Number of threads")
        ax.set_ylabel("Throughput (M req/s)")
        ax.set_title("Concurrent Throughput vs Thread Count")
        ax.legend()
        ax.set_xticks(thread_counts)
        fig.tight_layout()
        out = os.path.join(out_dir, "concurrent_throughput.png")
        fig.savefig(out, dpi=150)
        print(f"\nSaved {out}")


def _plot_normalised(all_results, thread_counts, out_dir):
    """Throughput normalised to LRU at each thread count — mirrors paper Fig. 13."""
    with plt.style.context(STYLE):
        fig, ax = plt.subplots()
        for cls, kw, name, color in CONCURRENT_SPECS:
            norm = []
            for t in thread_counts:
                lru_rps = all_results["LRU"][t]["throughput_rps"]
                my_rps  = all_results[name][t]["throughput_rps"]
                norm.append(my_rps / lru_rps if lru_rps > 0 else 0)
            ax.plot(thread_counts, norm, marker="s", label=name, color=color, linewidth=2)
        ax.axhline(1.0, linestyle="--", color="gray", linewidth=1, label="LRU baseline")
        ax.set_xlabel("Number of threads")
        ax.set_ylabel("Throughput / LRU throughput")
        ax.set_title("Normalised Throughput vs Thread Count\n(mirrors S3-FIFO paper Fig. 13)")
        ax.legend()
        ax.set_xticks(thread_counts)
        fig.tight_layout()
        out = os.path.join(out_dir, "concurrent_normalised.png")
        fig.savefig(out, dpi=150)
        print(f"Saved {out}")


def _plot_lock_profile(all_results, out_dir):
    """Bar chart: avg time-in-lock per hit vs miss for each policy (1-thread)."""
    t1 = list(all_results[list(all_results)[0]].keys())[0]  # first thread count
    names  = [n for _, _, n, _ in CONCURRENT_SPECS]
    colors = [c for _, _, _, c in CONCURRENT_SPECS]
    hit_ns  = [all_results[n][t1]["avg_lock_ns_hit"]  for n in names]
    miss_ns = [all_results[n][t1]["avg_lock_ns_miss"] for n in names]

    x   = np.arange(len(names))
    w   = 0.35
    with plt.style.context({**STYLE, "figure.figsize": (8, 4)}):
        fig, ax = plt.subplots()
        bars1 = ax.bar(x - w/2, hit_ns,  w, label="Hit path", alpha=0.85,
                       color=[c for c in colors])
        bars2 = ax.bar(x + w/2, miss_ns, w, label="Miss path", alpha=0.55,
                       color=[c for c in colors])
        ax.set_xticks(x)
        ax.set_xticklabels(names)
        ax.set_ylabel("Avg time in critical section (ns)")
        ax.set_title("Lock Hold Time per Access Type\n"
                     "(LRU locks on hits; others lock only on misses)")
        ax.legend()
        fig.tight_layout()
        out = os.path.join(out_dir, "lock_profile.png")
        fig.savefig(out, dpi=150)
        print(f"Saved {out}")


def _print_table(all_results, thread_counts):
    print("\n── Throughput Table (M req/s) ──")
    header = f"{'Policy':<12}" + "".join(f"{t:>8}T" for t in thread_counts)
    print(header)
    print("-" * len(header))
    for _, _, name, _ in CONCURRENT_SPECS:
        row = f"{name:<12}"
        for t in thread_counts:
            row += f"{all_results[name][t]['throughput_rps']/1e6:>9.2f}"
        print(row)

    print("\n── Normalised to LRU ──")
    header2 = f"{'Policy':<12}" + "".join(f"{t:>8}T" for t in thread_counts)
    print(header2)
    print("-" * len(header2))
    for _, _, name, _ in CONCURRENT_SPECS:
        row = f"{name:<12}"
        for t in thread_counts:
            lru_rps = all_results["LRU"][t]["throughput_rps"]
            my_rps  = all_results[name][t]["throughput_rps"]
            ratio   = my_rps / lru_rps if lru_rps > 0 else 0
            row += f"{ratio:>9.2f}x"
        print(row)


# ── entry point ────────────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--trace",       type=str, default=None)
    p.add_argument("--synthetic",   action="store_true")
    p.add_argument("--n-objects",   type=int,   default=50_000)
    p.add_argument("--n-requests",  type=int,   default=500_000)
    p.add_argument("--alpha",       type=float, default=1.0)
    p.add_argument("--threads",     type=str,   default="1,2,4,8,16",
                   help="Comma-separated thread counts")
    p.add_argument("--wss-frac",    type=float, default=0.1,
                   help="Cache size as fraction of unique objects")
    p.add_argument("--out",         type=str,   default="results/concurrent")
    args = p.parse_args()

    thread_counts = [int(x) for x in args.threads.split(",")]

    if args.synthetic or not args.trace:
        print(f"Generating Zipf trace: {args.n_requests:,} requests, "
              f"{args.n_objects:,} objects, α={args.alpha}")
        requests = gen_zipf(args.n_requests, args.n_objects,
                            alpha=args.alpha, seed=42, annotate=False)
    else:
        print(f"Loading {args.trace} ...")
        requests = read_oracle_general(args.trace)

    stats = trace_stats(requests)
    print(f"Trace: {stats['n_requests']:,} requests, "
          f"{stats['n_unique_obj']:,} unique objects")

    trace_pairs = [(r.obj_id, r.obj_size) for r in requests]
    run_benchmark(trace_pairs, stats["n_unique_obj"], thread_counts, args.wss_frac, args.out)


if __name__ == "__main__":
    main()
