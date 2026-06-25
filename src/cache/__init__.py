from .base import CachePolicy, CacheStats
from .fifo import FIFO
from .lru import LRU
from .clock import Clock
from .two_q import TwoQ
from .arc import ARC
from .sieve import SIEVE
from .s3fifo import S3FIFO
from .s3fifo_adaptive import AdaptiveS3FIFO

# Ordered as they appear in the papers' comparison tables
ALL_POLICIES: dict[str, tuple] = {
    "fifo":        (FIFO,          {}),
    "lru":         (LRU,           {}),
    "clock":       (Clock,         {}),
    "2q":          (TwoQ,          {}),
    "arc":         (ARC,           {}),
    "sieve":       (SIEVE,         {}),
    "s3fifo":      (S3FIFO,        {"small_ratio": 0.1}),
    "adapts3fifo": (AdaptiveS3FIFO, {}),
}

__all__ = [
    "CachePolicy", "CacheStats",
    "FIFO", "LRU", "Clock", "TwoQ", "ARC",
    "SIEVE", "S3FIFO", "AdaptiveS3FIFO",
    "ALL_POLICIES",
]
