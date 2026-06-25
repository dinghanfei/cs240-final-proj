#!/usr/bin/env python3
"""
Download public cache traces used in the S3-FIFO and SIEVE papers.

Traces are hosted at the CMU PDL FTP server and are in oracleGeneral
binary format (zstd-compressed, .bin.zst).

Usage
-----
# List available traces
python3 scripts/download_traces.py --list

# Download a sample Twitter trace (small, ~30 MB)
python3 scripts/download_traces.py --dataset twitter --name cluster17

# Download all wiki traces
python3 scripts/download_traces.py --dataset wiki

# Download to custom directory
python3 scripts/download_traces.py --dataset twitter --name cluster17 --out-dir mytraces/
"""

import argparse
import os
import sys
import urllib.request
import urllib.error

BASE_URL = "https://ftp.pdl.cmu.edu/pub/datasets/twemcacheWorkload/cacheDatasets"

# Subset of publicly available traces used in the papers.
# Format: {dataset: {name: filename}}
TRACE_CATALOG = {
    "twitter": {
        "cluster17": "cluster17.bin.zst",
        "cluster18": "cluster18.bin.zst",
        "cluster24": "cluster24.bin.zst",
        "cluster52": "cluster52.bin.zst",
    },
    "wiki": {
        "wiki_2019t": "wiki_2019t.bin.zst",
        "wiki_2019u": "wiki_2019u.bin.zst",
        "wiki_2019v": "wiki_2019v.bin.zst",
    },
    "tencentPhoto": {
        "tencent_photo1": "tencent_photo1.bin.zst",
        "tencent_photo2": "tencent_photo2.bin.zst",
    },
    "metaKV": {
        "metaKV_1": "metaKV_1.bin.zst",
        "metaKV_2": "metaKV_2.bin.zst",
        "metaKV_3": "metaKV_3.bin.zst",
    },
}


def list_traces():
    print("Available traces (dataset/name):")
    for dataset, traces in TRACE_CATALOG.items():
        for name in traces:
            print(f"  {dataset}/{name}")


def download(url: str, dest: str):
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    print(f"Downloading {url}")
    try:
        def _progress(block, block_size, total):
            if total > 0:
                pct = min(100, 100 * block * block_size / total)
                print(f"\r  {pct:.0f}%  {block*block_size/1e6:.1f} MB", end="", flush=True)

        urllib.request.urlretrieve(url, dest, reporthook=_progress)
        print(f"\n  Saved to {dest}  ({os.path.getsize(dest)/1e6:.1f} MB)")
    except urllib.error.URLError as e:
        print(f"\n  ERROR downloading {url}: {e}")
        if os.path.exists(dest):
            os.remove(dest)
        return False
    return True


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--list",      action="store_true", help="List available traces")
    p.add_argument("--dataset",   type=str, help="Dataset name (twitter, wiki, ...)")
    p.add_argument("--name",      type=str, default=None,
                   help="Specific trace name within dataset (omit = all)")
    p.add_argument("--out-dir",   type=str, default="traces",
                   help="Output directory (default: traces/)")
    args = p.parse_args()

    if args.list:
        list_traces()
        return

    if not args.dataset:
        print("Specify --dataset or --list. Use --help for usage.")
        sys.exit(1)

    dataset = args.dataset.lower()
    if dataset not in TRACE_CATALOG:
        print(f"Unknown dataset: {dataset}. Use --list to see options.")
        sys.exit(1)

    traces = TRACE_CATALOG[dataset]
    to_download = (
        {args.name: traces[args.name]} if args.name and args.name in traces
        else traces
    )
    if args.name and args.name not in traces:
        print(f"Unknown trace: {args.name} in dataset {dataset}.")
        list_traces()
        sys.exit(1)

    for name, filename in to_download.items():
        url  = f"{BASE_URL}/{dataset}/{filename}"
        dest = os.path.join(args.out_dir, dataset, filename)
        if os.path.exists(dest):
            print(f"Already exists: {dest}  (skipping)")
            continue
        download(url, dest)


if __name__ == "__main__":
    main()
