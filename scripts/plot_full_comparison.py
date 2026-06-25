"""
Generate all figures for results/full_comparison/:
  mrc_all_policies.png       — MRC across WSS fractions, all 8 policies, 3 alphas
  throughput_all.png         — throughput bar chart, all 8 policies, 3 alphas
  adaptive_trajectory.png    — AdaptS3FIFO small_ratio + GHR evolution
  pareto.png                 — Pareto scatter (run via plot_pareto.py if preferred)

Usage:
  python3 scripts/plot_full_comparison.py
  python3 scripts/plot_full_comparison.py --out results/full_comparison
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
from src.simulator import sweep_wss_fractions, DEFAULT_WSS_FRACTIONS
from src.cache import ALL_POLICIES
from src.cache.s3fifo_adaptive import AdaptiveS3FIFO

ALPHAS = [0.75, 1.0, 1.5]

STYLE = {
    "FIFO":        {"color": "#7890A8", "marker": "s",  "ls": "-"},
    "LRU":         {"color": "#E07B54", "marker": "D",  "ls": "-"},
    "Clock":       {"color": "#F5C542", "marker": "^",  "ls": "-"},
    "TwoQ":        {"color": "#72B07A", "marker": "v",  "ls": "--"},
    "ARC":         {"color": "#A76FBB", "marker": "P",  "ls": "--"},
    "SIEVE":       {"color": "#38A1DB", "marker": "o",  "ls": "-"},
    "S3FIFO":      {"color": "#E84B4B", "marker": "*",  "ls": "-"},
    "AdaptS3FIFO": {"color": "#1A6E3A", "marker": "H",  "ls": "--"},
}

DISPLAY = {
    "FIFO": "FIFO", "LRU": "LRU", "Clock": "Clock",
    "TwoQ": "2Q",   "ARC": "ARC", "SIEVE": "SIEVE",
    "S3FIFO": "S3-FIFO", "AdaptS3FIFO": "Adaptive S3-FIFO",
}


def load_traces(trace_dir):
    data = {}
    for a in ALPHAS:
        path = os.path.join(trace_dir, f"zipf_alpha{a}.bin")
        if not os.path.exists(path):
            print(f"  Trace not found: {path} — skipping α={a}")
            continue
        print(f"  Loading α={a} …", end=" ", flush=True)
        reqs = read_oracle_general(path)
        print(f"{len(reqs):,} requests, {trace_stats(reqs)['n_unique_obj']:,} unique objects")
        data[a] = reqs
    return data


def legend_handles():
    handles = [
        mpatches.Patch(color=STYLE[n]["color"], label=DISPLAY[n])
        for n in STYLE
    ]
    return handles


# ── Figure 1: MRC ─────────────────────────────────────────────────────────────

def plot_mrc(all_traces, out_dir):
    print("\nGenerating MRC figure …")
    specs = [(cls, kw) for _, (cls, kw) in ALL_POLICIES.items()]
    n = len(all_traces)
    fig, axes = plt.subplots(1, n, figsize=(6 * n, 4.8), squeeze=False)
    fig.patch.set_facecolor("white")

    for col, (alpha, reqs) in enumerate(sorted(all_traces.items())):
        ax = axes[0][col]
        print(f"  α={alpha} MRC sweep …", flush=True)
        results = sweep_wss_fractions(specs, reqs,
                                      fractions=DEFAULT_WSS_FRACTIONS,
                                      verbose=False)
        for name in STYLE:
            if name not in results:
                continue
            s = STYLE[name]
            mrs = [r.miss_ratio for r in results[name]]
            ax.plot(DEFAULT_WSS_FRACTIONS, mrs,
                    color=s["color"], marker=s["marker"], markersize=5,
                    linestyle=s["ls"], linewidth=1.6, label=DISPLAY[name])

        ax.set_xscale("log")
        ax.set_xlabel("Cache size / WSS", fontsize=11)
        if col == 0:
            ax.set_ylabel("Miss Ratio", fontsize=11)
        ax.set_title(f"Zipf  α = {alpha}", fontsize=12, fontweight="bold")
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
        ax.set_xticks(DEFAULT_WSS_FRACTIONS)
        ax.get_xaxis().set_major_formatter(
            plt.FuncFormatter(lambda v, _: f"{v:.1%}"))
        ax.tick_params(axis="x", labelrotation=45, labelsize=8)
        ax.grid(True, linestyle=":", alpha=0.4, color="#CCCCCC")
        ax.spines[["top", "right"]].set_visible(False)

    fig.legend(handles=legend_handles(),
               loc="lower center", ncol=4, fontsize=9,
               frameon=False, bbox_to_anchor=(0.5, -0.12))
    fig.suptitle("Miss Ratio Curves — All Policies",
                 fontsize=13, fontweight="bold", y=1.02)
    plt.tight_layout()
    out = os.path.join(out_dir, "mrc_all_policies.png")
    plt.savefig(out, dpi=160, bbox_inches="tight", facecolor="white")
    print(f"  Saved → {out}")
    plt.close(fig)


# ── Figure 2: Throughput ──────────────────────────────────────────────────────

def plot_throughput(all_traces, out_dir):
    print("\nGenerating throughput figure …")
    specs = [(cls, kw) for _, (cls, kw) in ALL_POLICIES.items()]
    names = list(STYLE.keys())
    n = len(all_traces)
    fig, axes = plt.subplots(1, n, figsize=(5 * n, 4.5), squeeze=False)
    fig.patch.set_facecolor("white")

    for col, (alpha, reqs) in enumerate(sorted(all_traces.items())):
        ax = axes[0][col]
        wss = trace_stats(reqs)["n_unique_obj"]
        cap = max(1, int(0.10 * wss))
        print(f"  α={alpha} throughput …", flush=True)
        results = run_all_policies(specs, reqs, capacity=cap)
        res_map = {r.policy_name: r for r in results}

        tps = [res_map[n].throughput_rps / 1e6 if n in res_map else 0 for n in names]
        colors = [STYLE[n]["color"] for n in names]
        bars = ax.bar(range(len(names)), tps, color=colors, width=0.6)
        for bar, v in zip(bars, tps):
            if v > 0:
                ax.text(bar.get_x() + bar.get_width() / 2,
                        bar.get_height() + 0.02 * max(tps),
                        f"{v:.1f}", ha="center", va="bottom", fontsize=7.5)

        ax.set_xticks(range(len(names)))
        ax.set_xticklabels([DISPLAY[n] for n in names],
                           rotation=35, ha="right", fontsize=9)
        ax.set_ylabel("Throughput (M req/s)" if col == 0 else "", fontsize=11)
        ax.set_title(f"Zipf  α = {alpha}  |  10% WSS",
                     fontsize=12, fontweight="bold")
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(True, axis="y", linestyle=":", alpha=0.4, color="#CCCCCC")

    fig.suptitle("Throughput Comparison — All Policies",
                 fontsize=13, fontweight="bold", y=1.02)
    plt.tight_layout()
    out = os.path.join(out_dir, "throughput_all.png")
    plt.savefig(out, dpi=160, bbox_inches="tight", facecolor="white")
    print(f"  Saved → {out}")
    plt.close(fig)


# ── Figure 3: Adaptive trajectory ────────────────────────────────────────────

def plot_adaptive_trajectory(all_traces, out_dir):
    print("\nGenerating adaptive trajectory figure …")
    n = len(all_traces)
    fig, axes = plt.subplots(2, n, figsize=(5.5 * n, 7), squeeze=False)
    fig.patch.set_facecolor("white")

    for col, (alpha, reqs) in enumerate(sorted(all_traces.items())):
        wss = trace_stats(reqs)["n_unique_obj"]
        cap = max(1, int(0.10 * wss))
        print(f"  α={alpha} adaptation trajectory …", flush=True)

        c = AdaptiveS3FIFO(cap)
        for r in reqs:
            c.access(r.obj_id)

        log = c.adaptation_log
        if not log:
            continue
        steps = [s for s, _, _ in log]
        ratios = [r for _, r, _ in log]
        ghrs   = [g for _, _, g in log]

        ax_r = axes[0][col]
        ax_r.plot(steps, ratios, color=STYLE["AdaptS3FIFO"]["color"],
                  linewidth=1.5)
        ax_r.axhline(0.10, color=STYLE["S3FIFO"]["color"],
                     linestyle="--", linewidth=1.2, label="S3-FIFO fixed (0.10)")
        ax_r.set_ylabel("small_ratio" if col == 0 else "", fontsize=10)
        ax_r.set_title(f"Zipf  α = {alpha}", fontsize=12, fontweight="bold")
        ax_r.set_ylim(0, 0.22)
        ax_r.legend(fontsize=8, frameon=False)
        ax_r.spines[["top", "right"]].set_visible(False)
        ax_r.grid(True, linestyle=":", alpha=0.4, color="#CCCCCC")

        ax_g = axes[1][col]
        ax_g.plot(steps, ghrs, color="#888888", linewidth=1.2, alpha=0.8)
        ax_g.axhline(0.20, color="tomato", linestyle="--",
                     linewidth=1.0, label="threshold (0.20)")
        ax_g.set_xlabel("Adaptation step", fontsize=10)
        ax_g.set_ylabel("Ghost hit rate" if col == 0 else "", fontsize=10)
        ax_g.set_ylim(0, 0.5)
        ax_g.legend(fontsize=8, frameon=False)
        ax_g.spines[["top", "right"]].set_visible(False)
        ax_g.grid(True, linestyle=":", alpha=0.4, color="#CCCCCC")

    fig.suptitle(
        "Adaptive S3-FIFO: small_ratio adaptation trajectory\n"
        "GHR > 0.20 triggers Small shrink; dashed line = S3-FIFO's fixed 0.10",
        fontsize=12, fontweight="bold", y=1.01
    )
    plt.tight_layout()
    out = os.path.join(out_dir, "adaptive_trajectory.png")
    plt.savefig(out, dpi=160, bbox_inches="tight", facecolor="white")
    print(f"  Saved → {out}")
    plt.close(fig)


# ── main ──────────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out",       default="results/full_comparison")
    ap.add_argument("--trace-dir", default="traces")
    ap.add_argument("--skip",      nargs="*", default=[],
                    help="figures to skip: mrc throughput trajectory pareto")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    print("Loading traces …")
    all_traces = load_traces(args.trace_dir)
    if not all_traces:
        sys.exit("No traces found.")

    if "mrc" not in args.skip:
        plot_mrc(all_traces, args.out)
    if "throughput" not in args.skip:
        plot_throughput(all_traces, args.out)
    if "trajectory" not in args.skip:
        plot_adaptive_trajectory(all_traces, args.out)
    if "pareto" not in args.skip:
        import subprocess, sys as _sys
        print("\nGenerating Pareto figure …")
        subprocess.run(
            [_sys.executable, "scripts/plot_pareto.py",
             "--out", os.path.join(args.out, "pareto.png")],
            check=True
        )

    print("\nAll figures saved to", args.out)


if __name__ == "__main__":
    main()
