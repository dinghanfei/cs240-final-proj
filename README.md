# Cache Eviction Policy Simulator

**CS 240 Algorithm Design Project** — Guanlin Zhu & Hanfei Ding

A pure-Python simulator for studying greedy cache eviction algorithms, built
to replicate the evaluation methodology of the S3-FIFO (SOSP 2023) and SIEVE
(NSDI 2024) papers by Juncheng Yang et al. The project implements eight
policies — from classical baselines to state-of-the-art and our own adaptive
extension — and evaluates them on synthetic Zipfian traces.

---

## Implemented Algorithms

| Policy | Description |
|--------|-------------|
| **FIFO** | Evicts oldest-inserted object; no metadata on hits |
| **LRU** | Evicts least recently used; reorders list on every hit |
| **Clock** | Approximates LRU with a single reference bit per object |
| **2Q** | Two queues + ghost; filters one-hit wonders before long-term storage |
| **ARC** | Adaptive recency/frequency balance; four lists |
| **SIEVE** | Lock-free hit path (set visited bit); hand evicts first unvisited object |
| **S3-FIFO** | Three FIFO queues (Small/Main/Ghost); frequency-capped promotion |
| **Adaptive S3-FIFO** | Extends S3-FIFO with GHR-driven online tuning of the Small-queue ratio |

---

## Repository Structure

```
.
├── src/
│   ├── cache/            # All eviction policies
│   │   ├── base.py       # CachePolicy ABC + CacheStats
│   │   ├── fifo.py
│   │   ├── lru.py
│   │   ├── clock.py
│   │   ├── two_q.py
│   │   ├── arc.py
│   │   ├── sieve.py
│   │   ├── s3fifo.py
│   │   └── s3fifo_adaptive.py

├── scripts/
│   ├── data_gen.py              # CLI trace generator
│   ├── run_sim.py               # CLI simulator (mirrors libCacheSim's cachesim)
│   ├── plot_mrc.py              # Miss Ratio Curve plotter
│   ├── plot_pareto.py           # Pareto scatter (miss ratio vs throughput)
│   ├── plot_full_comparison.py  # Regenerates all figures in results/full_comparison/
│   ├── plot_adaptive_mrc.py     # Adaptive S3-FIFO MRC + trajectory figure
│   └── plot_adaptive_diagram.py # Architecture illustration figure
│
├── tests/
│   ├── test_policies.py  # Unit tests for all 8 policies
│   ├── test_advanced.py  # Algorithm-specific correctness tests
│   └── test_trace.py     # Trace I/O and generator tests
│
├── traces/               # Trace files (gitignored)
└── results/              # Output plots (gitignored; reproduced by scripts)
    └── full_comparison/  # Main evaluation figures
```

---

## Installation

**Python 3.11+** required.

```bash
pip install matplotlib numpy pytest
```

---

## Quick Start

### 1 — Generate synthetic traces

```bash
python3 scripts/data_gen.py -m 100000 -n 1000000 --alpha 0.75 --bin-output traces/zipf_alpha0.75.bin
python3 scripts/data_gen.py -m 100000 -n 1000000 --alpha 1.0  --bin-output traces/zipf_alpha1.0.bin
python3 scripts/data_gen.py -m 100000 -n 5000000 --alpha 1.5  --bin-output traces/zipf_alpha1.5.bin
```

### 2 — Run the simulator

```bash
# Sweep all 8 policies across default WSS fractions
python3 scripts/run_sim.py \
    traces/zipf_alpha1.0.bin oracleGeneral \
    fifo,lru,clock,2q,arc,sieve,s3fifo,adapts3fifo \
    0 --ignore-obj-size 1
```

### 3 — Regenerate all evaluation figures

```bash
python3 scripts/plot_full_comparison.py
```

Outputs to `results/full_comparison/`:
- `mrc_all_policies.png` — miss ratio curves across all policies and workloads
- `throughput_all.png` — throughput bar chart
- `pareto.png` — Pareto scatter (miss ratio vs throughput)
- `adaptive_trajectory.png` — Adaptive S3-FIFO ratio adaptation over time

```bash
# Adaptive S3-FIFO focused figure (MRC + trajectory)
python3 scripts/plot_adaptive_mrc.py

# Architecture illustration
python3 scripts/plot_adaptive_diagram.py
```

---

## Adaptive S3-FIFO (Our Extension)

S3-FIFO uses a fixed Small-queue ratio of 10%. We extend it with online
adaptation driven by the **Ghost Hit Rate (GHR)**:

```
GHR = ghost_hits / (ghost_hits + cold_misses)
```

A high GHR means Main is evicting objects that are soon re-requested — a
direct symptom that Main is undersized. The controller starts at Small=15%
and only shrinks (min 3%), firing every 300 misses after a 1,000-miss warmup.

On high-skew workloads (α=1.0, 1.5), it converges to Small=3%/Main=97%,
outperforming S3-FIFO's fixed 10%/90% split. On low-skew (α=0.75), it
correctly stabilises at 10%, matching S3-FIFO without being told.

---

## Trace Format

Binary traces use the **oracleGeneral** format (24 bytes/record):

```
Offset  Type       Field
0       uint32_t   timestamp
4       uint64_t   obj_id
12      uint32_t   obj_size
16      int64_t    next_access_vtime  (-1 if never)
```

---

## Running Tests

```bash
python3 -m pytest tests/ -v
```

---

## References

- Yang et al. **FIFO Queues are All You Need for Cache Eviction.** SOSP 2023.
- Zhang et al. **SIEVE is Simpler than LRU.** NSDI 2024.
- Megiddo & Modha. **ARC: A Self-Tuning Replacement Cache.** FAST 2003.
- Johnson & Shasha. **2Q: A Low Overhead Buffer Management Algorithm.** VLDB 1994.
