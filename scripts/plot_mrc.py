#!/usr/bin/env python3
"""
Miss Ratio Curve (MRC) plotter — matches the plot_mrc_size.py script
from the SIEVE paper repo.

Generates miss ratio curves as a function of cache size (as WSS fraction),
plus supplementary plots matching the S3-FIFO paper figures.

Usage
-----
# MRC sweep on a binary trace
python3 scripts/plot_mrc.py traces/zipf1.0.bin --format oracleGeneral --out results/

# MRC on a pre-generated synthetic trace (no file needed)
python3 scripts/plot_mrc.py --synthetic --n-objects 100000 --n-requests 1000000 \
        --alpha 1.0 --out results/

# With real downloaded trace
python3 scripts/plot_mrc.py traces/twitter/cluster17.bin.zst --format oracleGeneral \
        --out results/twitter_cluster17/
"""

import argparse
import sys
import os
import time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

from src.cache import FIFO, LRU, SIEVE, S3FIFO
from src.trace import (
    read_oracle_general, read_csv, read_simple, trace_stats,
    gen_zipf, gen_uniform, gen_sequential,
)
from src.simulator import (
    sweep_wss_fractions, sweep_absolute, print_table, DEFAULT_WSS_FRACTIONS,
)

POLICY_SPECS = [
    (FIFO,   {}, "FIFO",    "#4e79a7"),
    (LRU,    {}, "LRU",     "#f28e2b"),
    (SIEVE,  {}, "SIEVE",   "#59a14f"),
    (S3FIFO, {"small_ratio": 0.1}, "S3-FIFO", "#e15759"),
]

STYLE = {
    "figure.figsize":    (7, 4.5),
    "axes.spines.top":   False,
    "axes.spines.right": False,
    "font.size":         11,
}


def load_trace(args):
    if args.synthetic:
        dist = getattr(args, "dist", "zipf")
        alpha = getattr(args, "alpha", 1.0)
        print(f"Generating synthetic {dist} trace: "
              f"{args.n_requests:,} requests, {args.n_objects:,} objects, α={alpha}",
              file=sys.stderr)
        if dist == "zipf":
            return gen_zipf(args.n_requests, args.n_objects, alpha=alpha,
                            seed=42, annotate=False)
        elif dist == "uniform":
            return gen_uniform(args.n_requests, args.n_objects, seed=42, annotate=False)
        else:
            return gen_sequential(args.n_requests, args.n_objects)

    fmt = args.format
    path = args.trace
    print(f"Loading {path} ({fmt}) ...", file=sys.stderr)
    if fmt == "oracleGeneral":
        return read_oracle_general(path, max_requests=getattr(args, "max_requests", 0))
    elif fmt == "csv":
        return read_csv(path)
    else:
        return read_simple(path)


def plot_mrc(requests, out_dir: str, title_suffix: str = "", ignore_obj_size: bool = True):
    """Generate the main miss-ratio-curve (MRC) plot."""
    os.makedirs(out_dir, exist_ok=True)
    stats = trace_stats(requests)
    print(f"Trace stats: {stats}", file=sys.stderr)

    policy_specs = [(cls, kw) for cls, kw, _, _ in POLICY_SPECS]

    results = sweep_wss_fractions(
        policy_specs,
        requests,
        fractions=DEFAULT_WSS_FRACTIONS,
        warmup=0,
        ignore_obj_size=ignore_obj_size,
        verbose=True,
    )

    fracs = DEFAULT_WSS_FRACTIONS
    with plt.style.context(STYLE):
        fig, ax = plt.subplots()
        for cls, kw, name, color in POLICY_SPECS:
            mrs = [r.miss_ratio for r in results[cls.__name__]]
            ax.plot(fracs, mrs, marker="o", label=name, color=color, linewidth=2)

        ax.set_xlabel("Cache size / Working-set size")
        ax.set_ylabel("Miss ratio")
        title = f"Miss Ratio Curve{' — ' + title_suffix if title_suffix else ''}"
        ax.set_title(title)
        ax.legend()
        ax.yaxis.set_major_formatter(mticker.PercentFormatter(1.0))
        ax.set_xscale("log")
        ax.set_xticks(fracs)
        ax.get_xaxis().set_major_formatter(mticker.PercentFormatter(1.0))
        fig.tight_layout()

        out = os.path.join(out_dir, "mrc.png")
        fig.savefig(out, dpi=150)
        print(f"Saved {out}", file=sys.stderr)

    # Print table
    print("\n── Miss Ratio Table ──")
    print_table(results, fracs)


def plot_throughput(requests, out_dir: str, capacity: int = None, ignore_obj_size: bool = True):
    """Bar chart: throughput and latency by policy at a single cache size."""
    if capacity is None:
        n_unique = trace_stats(requests)["n_unique_obj"]
        capacity = max(1, int(n_unique * 0.1))   # default: 10% WSS

    os.makedirs(out_dir, exist_ok=True)
    from src.simulator.runner import run_single

    rows = []
    for cls, kw, name, color in POLICY_SPECS:
        policy = cls(capacity=capacity, **kw)
        size = 1 if ignore_obj_size else None
        r = run_single(policy, requests, warmup=0, ignore_obj_size=ignore_obj_size)
        rows.append((name, color, r.throughput_rps, r.ns_per_request))

    with plt.style.context(STYLE):
        fig, axes = plt.subplots(1, 2, figsize=(10, 4))

        nms  = [r[0] for r in rows]
        clrs = [r[1] for r in rows]

        ax = axes[0]
        rps = [r[2] / 1e6 for r in rows]
        bars = ax.bar(nms, rps, color=clrs, width=0.5)
        ax.set_ylabel("Throughput (M req/s)")
        ax.set_title(f"Throughput  (cap={capacity:,})")
        for bar, v in zip(bars, rps):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.01,
                    f"{v:.2f}", ha="center", va="bottom", fontsize=9)

        ax = axes[1]
        lat = [r[3] for r in rows]
        bars = ax.bar(nms, lat, color=clrs, width=0.5)
        ax.set_ylabel("Latency (ns/request)")
        ax.set_title("Per-request Latency")
        for bar, v in zip(bars, lat):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.3,
                    f"{v:.1f}", ha="center", va="bottom", fontsize=9)

        fig.tight_layout()
        out = os.path.join(out_dir, "throughput.png")
        fig.savefig(out, dpi=150)
        print(f"Saved {out}", file=sys.stderr)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("trace",        nargs="?", default=None,
                   help="Trace file path (omit if --synthetic)")
    p.add_argument("--format",     default="oracleGeneral",
                   choices=["oracleGeneral", "csv", "simple"])
    p.add_argument("--synthetic",  action="store_true")
    p.add_argument("--dist",       default="zipf",
                   choices=["zipf", "uniform", "sequential"])
    p.add_argument("--n-objects",  type=int, default=100_000)
    p.add_argument("--n-requests", type=int, default=1_000_000)
    p.add_argument("--alpha",      type=float, default=1.0)
    p.add_argument("--out",        default="results/", help="Output directory")
    p.add_argument("--ignore-obj-size", type=int, default=1)
    p.add_argument("--max-requests", type=int, default=0)
    args = p.parse_args()

    if not args.synthetic and not args.trace:
        p.error("Provide a trace file or use --synthetic")

    requests = load_trace(args)
    ignore   = bool(args.ignore_obj_size)

    suffix = ""
    if args.synthetic:
        suffix = f"{args.dist} α={args.alpha} N={args.n_objects:,}"
    elif args.trace:
        suffix = os.path.basename(args.trace)

    plot_mrc(requests, args.out, title_suffix=suffix, ignore_obj_size=ignore)
    plot_throughput(requests, args.out, ignore_obj_size=ignore)


if __name__ == "__main__":
    main()
