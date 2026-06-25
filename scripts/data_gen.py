#!/usr/bin/env python3
"""
Synthetic trace generator — matches the S3-FIFO data_gen.py interface.

Usage examples
--------------
# Generate 1M requests over 1M objects, Zipf α=1.0, output binary
python3 scripts/data_gen.py -m 1000000 -n 1000000 --alpha 1.0 --bin-output traces/zipf1.0.bin

# With fixed object size (4000 bytes)
python3 scripts/data_gen.py -m 100000 -n 1000000 --alpha 1.0 --obj-size 4000 --bin-output traces/zipf1.0_4k.bin

# Uniform distribution
python3 scripts/data_gen.py -m 100000 -n 1000000 --dist uniform --bin-output traces/uniform.bin

# Print first 10 lines to stdout (text mode)
python3 scripts/data_gen.py -m 10000 -n 100000 --alpha 1.0 --text-output -
"""

import argparse
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.trace import gen_zipf, gen_uniform, gen_sequential, write_oracle_general


def main():
    p = argparse.ArgumentParser(
        description="Generate synthetic cache traces in oracleGeneral binary format"
    )
    p.add_argument("-m", "--n-objects",   type=int,   default=1_000_000,
                   help="Number of distinct objects (working-set size)")
    p.add_argument("-n", "--n-requests",  type=int,   default=10_000_000,
                   help="Total number of requests")
    p.add_argument("--alpha",            type=float, default=1.0,
                   help="Zipf exponent  (higher = more skewed, ignored for uniform/sequential)")
    p.add_argument("--dist",             type=str,   default="zipf",
                   choices=["zipf", "uniform", "sequential"],
                   help="Access-pattern distribution")
    p.add_argument("--obj-size",         type=int,   default=1,
                   help="Fixed object size in bytes (1 = unit-size model)")
    p.add_argument("--time-span",        type=int,   default=7 * 24 * 3600,
                   help="Trace time span in seconds (default 7 days)")
    p.add_argument("--seed",             type=int,   default=42,
                   help="Random seed for reproducibility")
    p.add_argument("--no-annotate",      action="store_true",
                   help="Skip next_access_vtime annotation (faster for large traces)")
    p.add_argument("--bin-output",       type=str,   default=None,
                   help="Write oracleGeneral binary to this path (.bin or .bin.zst)")
    p.add_argument("--text-output",      type=str,   default=None,
                   help="Write human-readable CSV to this path (- = stdout)")
    p.add_argument("--compress",         action="store_true",
                   help="Compress binary output with zstd")
    args = p.parse_args()

    annotate = not args.no_annotate
    print(f"Generating {args.dist} trace: {args.n_requests:,} requests, "
          f"{args.n_objects:,} objects, α={args.alpha}", file=sys.stderr)

    if args.dist == "zipf":
        requests = gen_zipf(
            n_requests=args.n_requests,
            n_objects=args.n_objects,
            alpha=args.alpha,
            obj_size=args.obj_size,
            time_span=args.time_span,
            seed=args.seed,
            annotate=annotate,
        )
    elif args.dist == "uniform":
        requests = gen_uniform(
            n_requests=args.n_requests,
            n_objects=args.n_objects,
            obj_size=args.obj_size,
            seed=args.seed,
            annotate=annotate,
        )
    else:  # sequential
        requests = gen_sequential(
            n_requests=args.n_requests,
            n_objects=args.n_objects,
            obj_size=args.obj_size,
        )

    print(f"Generated {len(requests):,} requests", file=sys.stderr)

    if args.bin_output:
        os.makedirs(os.path.dirname(args.bin_output) or ".", exist_ok=True)
        write_oracle_general(requests, args.bin_output, compress=args.compress)
        size_mb = os.path.getsize(args.bin_output) / 1e6
        print(f"Written to {args.bin_output}  ({size_mb:.1f} MB)", file=sys.stderr)

    if args.text_output:
        fh = sys.stdout if args.text_output == "-" else open(args.text_output, "w")
        fh.write("# timestamp,obj_id,obj_size,next_access_vtime\n")
        for r in requests:
            fh.write(f"{r.timestamp},{r.obj_id},{r.obj_size},{r.next_access_vtime}\n")
        if args.text_output != "-":
            fh.close()
            print(f"Written to {args.text_output}", file=sys.stderr)

    if not args.bin_output and not args.text_output:
        print("No output specified. Use --bin-output or --text-output.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
