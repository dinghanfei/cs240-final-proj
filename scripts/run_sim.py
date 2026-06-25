#!/usr/bin/env python3
"""
Command-line cache simulator — mirrors the cachesim interface from libCacheSim.

Usage
-----
# Sweep default WSS fractions (matches S3-FIFO paper evaluation)
python3 scripts/run_sim.py traces/zipf1.0.bin oracleGeneral fifo,lru,sieve,s3fifo 0

# Fixed cache size
python3 scripts/run_sim.py traces/zipf1.0.bin oracleGeneral s3fifo 500

# Ignore object sizes (unit-size model, like --ignore-obj-size 1)
python3 scripts/run_sim.py traces/zipf1.0.bin oracleGeneral fifo,lru,sieve,s3fifo 0 --ignore-obj-size 1

# CSV trace
python3 scripts/run_sim.py traces/mytrace.csv csv lru 1000 --time-col 0 --obj-id-col 1

# Custom WSS fractions
python3 scripts/run_sim.py trace.bin oracleGeneral s3fifo 0 --fractions 0.01,0.05,0.1,0.2,0.5
"""

import argparse
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.cache import ALL_POLICIES, FIFO, LRU, SIEVE, S3FIFO
from src.trace import (
    read_oracle_general, read_csv, read_simple, trace_stats
)
from src.simulator import (
    sweep_wss_fractions, sweep_absolute, print_table, DEFAULT_WSS_FRACTIONS
)


def parse_policies(spec: str):
    """Parse comma-separated policy names into (class, kwargs) list."""
    specs = []
    for name in spec.split(","):
        name = name.strip().lower()
        if name not in ALL_POLICIES:
            print(f"Unknown policy: {name}. Choose from: {list(ALL_POLICIES)}")
            sys.exit(1)
        cls, kw = ALL_POLICIES[name]
        specs.append((cls, kw))
    return specs


def main():
    p = argparse.ArgumentParser(
        description="Cache eviction simulator (libCacheSim-compatible CLI)"
    )
    p.add_argument("trace",        help="Path to trace file")
    p.add_argument("trace_format", choices=["oracleGeneral", "csv", "simple"],
                   help="Trace format")
    p.add_argument("algos",        help="Comma-separated policies: fifo,lru,sieve,s3fifo")
    p.add_argument("cache_size",   type=int,
                   help="Cache capacity (objects). 0 = sweep default WSS fractions")
    p.add_argument("--ignore-obj-size", type=int, default=1,
                   help="1 = unit-size model (default), 0 = use obj_size field")
    p.add_argument("--fractions",  type=str, default=None,
                   help="Comma-separated WSS fractions for sweep (overrides default)")
    p.add_argument("--warmup",     type=int, default=0,
                   help="Number of warmup requests (not counted in stats)")
    p.add_argument("--max-requests", type=int, default=0,
                   help="Truncate trace after N requests (0 = all)")
    # CSV-specific
    p.add_argument("--time-col",   type=int, default=0)
    p.add_argument("--obj-id-col", type=int, default=1)
    p.add_argument("--obj-size-col", type=int, default=2)
    p.add_argument("--delimiter",  type=str, default=",")
    p.add_argument("--has-header", action="store_true")
    # S3-FIFO tuning
    p.add_argument("--s3fifo-small-ratio", type=float, default=0.1,
                   help="S3-FIFO small queue fraction of capacity")

    args = p.parse_args()

    # Load trace
    print(f"Loading {args.trace} ({args.trace_format}) ...", flush=True)
    if args.trace_format == "oracleGeneral":
        requests = read_oracle_general(args.trace, max_requests=args.max_requests)
    elif args.trace_format == "csv":
        requests = read_csv(
            args.trace,
            time_col=args.time_col,
            obj_id_col=args.obj_id_col,
            obj_size_col=args.obj_size_col,
            delimiter=args.delimiter,
            has_header=args.has_header,
            max_requests=args.max_requests,
        )
    else:
        requests = read_simple(args.trace, max_requests=args.max_requests)

    stats = trace_stats(requests)
    print(
        f"Trace: {stats['n_requests']:,} requests, "
        f"{stats['n_unique_obj']:,} unique objects, "
        f"{stats['total_bytes']:,} bytes WSS"
    )

    # Build policy specs (apply CLI overrides)
    policy_specs = parse_policies(args.algos)
    # Override s3fifo small_ratio if user specified it
    updated = []
    for cls, kw in policy_specs:
        if cls is S3FIFO:
            kw = {**kw, "small_ratio": args.s3fifo_small_ratio}
        updated.append((cls, kw))
    policy_specs = updated

    ignore = bool(args.ignore_obj_size)

    if args.cache_size == 0:
        # WSS fraction sweep
        fractions = (
            [float(f) for f in args.fractions.split(",")]
            if args.fractions else DEFAULT_WSS_FRACTIONS
        )
        print(f"\nSweeping WSS fractions: {fractions}")
        results = sweep_wss_fractions(
            policy_specs, requests,
            fractions=fractions,
            warmup=args.warmup,
            ignore_obj_size=ignore,
            verbose=True,
        )
        print("\n── Miss Ratio Table ──")
        print_table(results, fractions)
    else:
        from src.simulator import run_all_policies
        print(f"\nCache size = {args.cache_size:,}")
        run_all_policies(
            policy_specs, requests, args.cache_size,
            warmup=args.warmup,
            ignore_obj_size=ignore,
            verbose=True,
        )


if __name__ == "__main__":
    main()
