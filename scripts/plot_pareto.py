"""
Pareto plot: miss ratio vs single-thread throughput for all 8 policies.

Runs the simulator on three Zipf traces (α=0.75, 1.0, 1.5) at a fixed
10% WSS cache size and plots each policy as a point.  The Pareto frontier
is drawn to highlight which policies dominate on the miss-ratio/throughput
trade-off.

Usage
-----
  python3 scripts/plot_pareto.py
  python3 scripts/plot_pareto.py --alpha 1.0          # single trace
  python3 scripts/plot_pareto.py --wss-frac 0.05
  python3 scripts/plot_pareto.py --out results/pareto.png
"""

import argparse, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np

from src.trace.reader import read_oracle_general, trace_stats
from src.simulator.runner import run_all_policies
from src.cache import ALL_POLICIES

# ── Per-policy visual identity ─────────────────────────────────────────────
STYLE = {
    "FIFO":        {"color": "#7890A8", "marker": "s",  "zorder": 4},
    "LRU":         {"color": "#E07B54", "marker": "D",  "zorder": 4},
    "Clock":       {"color": "#F5C542", "marker": "^",  "zorder": 4},
    "TwoQ":        {"color": "#72B07A", "marker": "v",  "zorder": 4},
    "ARC":         {"color": "#A76FBB", "marker": "P",  "zorder": 5},
    "SIEVE":       {"color": "#38A1DB", "marker": "o",  "zorder": 6},
    "S3FIFO":      {"color": "#E84B4B", "marker": "*",  "zorder": 6},
    "AdaptS3FIFO": {"color": "#1A6E3A", "marker": "H",  "zorder": 6},
}

DISPLAY = {
    "FIFO": "FIFO", "LRU": "LRU", "Clock": "Clock",
    "TwoQ": "2Q",   "ARC": "ARC", "SIEVE": "SIEVE",
    "S3FIFO": "S3-FIFO", "AdaptS3FIFO": "Adaptive S3-FIFO",
}


def pareto_frontier(points):
    """Return indices of Pareto-optimal points (lower miss ratio AND higher throughput)."""
    pts = np.array(points)   # shape (N, 2): col0=miss_ratio, col1=throughput
    dominated = np.zeros(len(pts), dtype=bool)
    for i, (mr_i, tp_i) in enumerate(pts):
        for j, (mr_j, tp_j) in enumerate(pts):
            if i == j:
                continue
            if mr_j <= mr_i and tp_j >= tp_i and (mr_j < mr_i or tp_j > tp_i):
                dominated[i] = True
                break
    frontier_idx = np.where(~dominated)[0]
    # sort by miss ratio for line drawing
    frontier_idx = frontier_idx[np.argsort(pts[frontier_idx, 0])]
    return frontier_idx


def run_trace(trace_path, wss_frac, label):
    print(f"  Running {label} …", end=" ", flush=True)
    reqs = read_oracle_general(trace_path)
    wss = trace_stats(reqs)["n_unique_obj"]
    capacity = max(1, int(wss_frac * wss))
    specs = [(cls, kw) for _, (cls, kw) in ALL_POLICIES.items()]
    results = run_all_policies(specs, reqs, capacity=capacity)
    print("done")
    return {r.policy_name: r for r in results}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--alpha",    default=None,
                    help="single alpha value; default runs 0.75, 1.0, 1.5")
    ap.add_argument("--wss-frac", type=float, default=0.10)
    ap.add_argument("--out",      default="results/pareto.png")
    ap.add_argument("--trace-dir", default="traces")
    args = ap.parse_args()

    alphas = [float(args.alpha)] if args.alpha else [0.75, 1.0, 1.5]
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)

    # ── collect results per alpha ─────────────────────────────────────────
    all_data = {}   # alpha → {policy_name: RunResult}
    for a in alphas:
        path = os.path.join(args.trace_dir, f"zipf_alpha{a}.bin")
        if not os.path.exists(path):
            print(f"Trace not found: {path} — skipping α={a}")
            continue
        all_data[a] = run_trace(path, args.wss_frac, f"Zipf α={a}")

    if not all_data:
        sys.exit("No traces found.")

    # ── one subplot per alpha ─────────────────────────────────────────────
    n = len(all_data)
    fig, axes = plt.subplots(1, n, figsize=(6.5 * n, 5.8), squeeze=False)
    fig.patch.set_facecolor("white")

    for ax_col, (alpha, results) in enumerate(sorted(all_data.items())):
        ax = axes[0][ax_col]

        # normalise throughput to FIFO=1.0 within this subplot
        fifo_tp = results["FIFO"].throughput_rps

        points = []
        for name in STYLE:
            if name not in results:
                continue
            r = results[name]
            mr = r.miss_ratio
            tp_norm = r.throughput_rps / fifo_tp
            points.append((mr, tp_norm, name))

        # draw Pareto frontier
        coords = [(mr, tp) for mr, tp, _ in points]
        frontier_idx = pareto_frontier(coords)
        frontier_pts = [coords[i] for i in frontier_idx]
        if frontier_pts:
            fx = [p[0] for p in frontier_pts]
            fy = [p[1] for p in frontier_pts]
            ax.plot(fx, fy, color="#AAAAAA", linewidth=1.2,
                    linestyle="--", zorder=2, label="Pareto frontier")
            ax.fill_betweenx(fy, fx, max(fx)*1.05,
                             alpha=0.06, color="#1A6E3A", zorder=1)

        # draw each policy
        for mr, tp_norm, name in points:
            s = STYLE[name]
            ax.scatter(mr, tp_norm, s=220, color=s["color"],
                       marker=s["marker"], zorder=s["zorder"],
                       edgecolors="white", linewidths=0.7)

        # axes cosmetics
        ax.set_xlabel("Miss Ratio  (lower is better ←)", fontsize=11)
        if ax_col == 0:
            ax.set_ylabel("Throughput  (normalised to FIFO)", fontsize=11)
        ax.set_title(f"Zipf  α = {alpha}  |  cache = {int(args.wss_frac*100)}% WSS",
                     fontsize=12, fontweight="bold", pad=8)
        ax.invert_xaxis()   # lower miss ratio → right = better
        ax.set_ylim(0, 1.18)
        ax.grid(True, linestyle=":", alpha=0.4, color="#CCCCCC")
        ax.spines[["top", "right"]].set_visible(False)


    # ── shared legend ─────────────────────────────────────────────────────
    legend_handles = [
        mpatches.Patch(color=STYLE[n]["color"], label=DISPLAY[n])
        for n in STYLE
    ]
    legend_handles.append(
        plt.Line2D([0], [0], color="#AAAAAA", linestyle="--",
                   linewidth=1.2, label="Pareto frontier")
    )
    fig.legend(handles=legend_handles,
               loc="lower center", ncol=len(STYLE)+1,
               fontsize=9, frameon=False,
               bbox_to_anchor=(0.5, -0.04))

    fig.suptitle(
        "Cache Policy Trade-off: Miss Ratio vs Throughput\n"
        "Pareto-optimal policies achieve low miss ratio AND high throughput simultaneously",
        fontsize=13, fontweight="bold", y=1.02
    )

    plt.tight_layout()
    plt.savefig(args.out, dpi=160, bbox_inches="tight",
                facecolor="white")
    print(f"\nSaved → {args.out}")


if __name__ == "__main__":
    main()
