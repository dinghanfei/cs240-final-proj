"""
Synthetic trace generators.  Matches the interface of S3-FIFO's data_gen.py
and can write oracleGeneral binary files directly.

oracleGeneral binary layout (little-endian, 24 bytes per record):
  uint32_t  timestamp          — second-resolution clock
  uint64_t  obj_id             — object identifier
  uint32_t  obj_size           — bytes
  int64_t   next_access_vtime  — virtual-time index of next access, or -1
"""

import random
import struct
import math
from typing import Optional

from .reader import Request, ORACLE_STRUCT

try:
    import zstandard as zstd
    _HAS_ZSTD = True
except ImportError:
    _HAS_ZSTD = False


# ── Zipf sampler ─────────────────────────────────────────────────────────

def _build_zipf_cdf(n_objects: int, alpha: float) -> list[float]:
    weights = [1.0 / (i ** alpha) for i in range(1, n_objects + 1)]
    total   = sum(weights)
    cdf, s  = [], 0.0
    for w in weights:
        s += w / total
        cdf.append(s)
    return cdf


def _zipf_sample(cdf: list[float], rng: random.Random) -> int:
    r  = rng.random()
    lo, hi = 0, len(cdf) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if cdf[mid] < r:
            lo = mid + 1
        else:
            hi = mid
    return lo          # 0-indexed object id


# ── next-access virtual-time annotation ──────────────────────────────────

def _annotate_nav(requests: list[Request]) -> list[Request]:
    """
    Fill in next_access_vtime for each request.
    next_access_vtime[i] = index j of the next request to the same object
    after position i, or -1 if the object is never accessed again.
    O(n) with a backward pass.
    """
    last_seen: dict[int, int] = {}
    annotated = list(requests)
    for i in range(len(annotated) - 1, -1, -1):
        oid = annotated[i].obj_id
        nav = last_seen.get(oid, -1)
        annotated[i] = Request(
            annotated[i].timestamp,
            oid,
            annotated[i].obj_size,
            nav,
        )
        last_seen[oid] = i
    return annotated


# ── generators ───────────────────────────────────────────────────────────

def gen_zipf(
    n_requests:  int,
    n_objects:   int,
    alpha:       float = 1.0,
    obj_size:    int   = 1,
    time_span:   int   = 7 * 24 * 3600,  # 7 days in seconds
    seed:        Optional[int] = None,
    annotate:    bool  = True,
) -> list[Request]:
    """
    Generate a Zipfian synthetic trace as a list of Request objects.

    Parameters
    ----------
    n_requests : number of cache accesses to generate
    n_objects  : working-set size (distinct object IDs)
    alpha      : Zipf exponent  (higher → more skewed)
    obj_size   : fixed object size in bytes (default 1 = unit-size model)
    time_span  : total time range in seconds  (timestamps spread uniformly)
    seed       : RNG seed for reproducibility
    annotate   : compute next_access_vtime (needed for OPT / analysis)
    """
    rng = random.Random(seed)
    cdf = _build_zipf_cdf(n_objects, alpha)
    dt  = time_span / n_requests   # seconds per request

    requests: list[Request] = []
    for i in range(n_requests):
        ts  = int(i * dt)
        oid = _zipf_sample(cdf, rng)
        requests.append(Request(ts, oid, obj_size, -1))

    if annotate:
        requests = _annotate_nav(requests)
    return requests


def gen_uniform(
    n_requests: int,
    n_objects:  int,
    obj_size:   int = 1,
    seed:       Optional[int] = None,
    annotate:   bool = True,
) -> list[Request]:
    """Uniform random trace — stress test for non-skewed workloads."""
    rng = random.Random(seed)
    requests = [
        Request(i, rng.randint(0, n_objects - 1), obj_size, -1)
        for i in range(n_requests)
    ]
    if annotate:
        requests = _annotate_nav(requests)
    return requests


def gen_sequential(n_requests: int, n_objects: int, obj_size: int = 1) -> list[Request]:
    """Cyclic sequential scan — worst case for LRU (thrashing pattern)."""
    requests = [
        Request(i, i % n_objects, obj_size, -1)
        for i in range(n_requests)
    ]
    return _annotate_nav(requests)


# ── binary I/O ────────────────────────────────────────────────────────────

def write_oracle_general(requests: list[Request], path: str, compress: bool = False):
    """
    Write requests in oracleGeneral binary format.
    If compress=True (or path ends with .zst), output is zstd-compressed.
    """
    use_zst = compress or path.endswith(".zst") or path.endswith(".zstd")
    if use_zst and not _HAS_ZSTD:
        raise ImportError("pip install zstandard  to write .zst files")

    raw = bytearray(ORACLE_STRUCT.size * len(requests))
    offset = 0
    for r in requests:
        ORACLE_STRUCT.pack_into(raw, offset, r.timestamp, r.obj_id, r.obj_size, r.next_access_vtime)
        offset += ORACLE_STRUCT.size

    if use_zst:
        cctx = zstd.ZstdCompressor(level=3)
        with open(path, "wb") as fh:
            fh.write(cctx.compress(bytes(raw)))
    else:
        with open(path, "wb") as fh:
            fh.write(raw)
