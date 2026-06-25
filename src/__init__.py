"""
Cache eviction policy simulator.
Mirrors the evaluation methodology of S3-FIFO (SOSP 2023) and SIEVE (NSDI 2024).
"""

from src.cache import FIFO, LRU, SIEVE, S3FIFO, CachePolicy, CacheStats, ALL_POLICIES
from src.trace import (
    Request,
    read_oracle_general, iter_oracle_general,
    read_csv, read_simple, trace_stats,
    gen_zipf, gen_uniform, gen_sequential,
    write_oracle_general,
)
from src.simulator import (
    RunResult,
    run_single, run_all_policies,
    sweep_wss_fractions, sweep_absolute,
    print_table, DEFAULT_WSS_FRACTIONS,
)
