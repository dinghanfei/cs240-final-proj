"""
Trace readers for oracleGeneral binary format and CSV.

oracleGeneral binary layout (little-endian, 24 bytes per record):
  uint32_t  timestamp          [0:4]
  uint64_t  obj_id             [4:12]
  uint32_t  obj_size           [12:16]
  int64_t   next_access_vtime  [16:24]   (-1 = no future access)

Files may be raw binary or zstd-compressed (.zst extension or auto-detected).
"""

import struct
import io
import os
from dataclasses import dataclass
from typing import Iterator

ORACLE_STRUCT = struct.Struct("<IQIq")   # 24 bytes
ORACLE_SIZE   = ORACLE_STRUCT.size       # == 24

# zstandard is optional; installed via: pip install zstandard
try:
    import zstandard as zstd
    _HAS_ZSTD = True
except ImportError:
    _HAS_ZSTD = False


@dataclass(slots=True)
class Request:
    timestamp: int           # seconds
    obj_id: int              # object identifier
    obj_size: int            # bytes (1 if unknown / unit-size)
    next_access_vtime: int   # -1 if never accessed again


# ── readers ───────────────────────────────────────────────────────────────

def _open_binary(path: str):
    """Return a file-like object that reads raw bytes (handles .zst)."""
    if path.endswith(".zst") or path.endswith(".zstd"):
        if not _HAS_ZSTD:
            raise ImportError("pip install zstandard  to read .zst traces")
        cctx = zstd.ZstdDecompressor()
        fh = open(path, "rb")
        return cctx.stream_reader(fh)
    return open(path, "rb")


def read_oracle_general(path: str, max_requests: int = 0) -> list[Request]:
    """
    Load an oracleGeneral binary trace into memory.

    Parameters
    ----------
    path         : path to .bin or .bin.zst file
    max_requests : stop after this many requests (0 = all)
    """
    requests: list[Request] = []
    with _open_binary(path) as fh:
        while True:
            chunk = fh.read(ORACLE_SIZE)
            if len(chunk) < ORACLE_SIZE:
                break
            ts, oid, size, nav = ORACLE_STRUCT.unpack(chunk)
            requests.append(Request(ts, oid, size, nav))
            if max_requests and len(requests) >= max_requests:
                break
    return requests


def iter_oracle_general(path: str, max_requests: int = 0) -> Iterator[Request]:
    """Streaming (memory-efficient) iterator over an oracleGeneral trace."""
    count = 0
    with _open_binary(path) as fh:
        while True:
            chunk = fh.read(ORACLE_SIZE)
            if len(chunk) < ORACLE_SIZE:
                break
            ts, oid, size, nav = ORACLE_STRUCT.unpack(chunk)
            yield Request(ts, oid, size, nav)
            count += 1
            if max_requests and count >= max_requests:
                break


def read_csv(
    path: str,
    time_col: int = 0,
    obj_id_col: int = 1,
    obj_size_col: int = 2,
    delimiter: str = ",",
    has_header: bool = False,
    max_requests: int = 0,
) -> list[Request]:
    """
    Load a CSV trace.  Missing or non-numeric size defaults to 1.

    Column indices are 0-based. Pass obj_size_col=-1 to skip size.
    """
    requests: list[Request] = []
    with open(path, "r") as fh:
        if has_header:
            next(fh)
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(delimiter)
            try:
                ts  = int(parts[time_col])
                oid = int(parts[obj_id_col])
            except (IndexError, ValueError):
                continue
            try:
                size = int(parts[obj_size_col]) if obj_size_col >= 0 else 1
            except (IndexError, ValueError):
                size = 1
            requests.append(Request(ts, oid, max(1, size), -1))
            if max_requests and len(requests) >= max_requests:
                break
    return requests


def read_simple(path: str, max_requests: int = 0) -> list[Request]:
    """
    Read a plain text trace: one object key per line (integer or string).
    String keys are mapped to integers. No timestamps or sizes.
    """
    requests: list[Request] = []
    str_map: dict[str, int] = {}
    counter = [0]

    def to_int(raw: str) -> int:
        try:
            return int(raw)
        except ValueError:
            if raw not in str_map:
                str_map[raw] = counter[0]
                counter[0] += 1
            return str_map[raw]

    with open(path) as fh:
        for i, line in enumerate(fh):
            raw = line.strip()
            if not raw or raw.startswith("#"):
                continue
            requests.append(Request(i, to_int(raw), 1, -1))
            if max_requests and len(requests) >= max_requests:
                break
    return requests


# ── trace stats ───────────────────────────────────────────────────────────

def trace_stats(requests: list[Request]) -> dict:
    """
    Compute basic working-set statistics used for cache size calibration.

    Returns
    -------
    n_requests      : total request count
    n_unique_obj    : number of distinct object IDs  (WSS by object count)
    total_bytes     : sum of first-access obj_size   (WSS in bytes)
    mean_obj_size   : average size of unique objects
    """
    seen: dict[int, int] = {}   # obj_id → first size
    for r in requests:
        if r.obj_id not in seen:
            seen[r.obj_id] = r.obj_size
    unique  = len(seen)
    total_b = sum(seen.values())
    return {
        "n_requests":   len(requests),
        "n_unique_obj": unique,
        "total_bytes":  total_b,
        "mean_obj_size": total_b / unique if unique else 0,
    }
