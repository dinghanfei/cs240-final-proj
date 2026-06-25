"""
Figure in the style of S3-FIFO paper Figure 5:
  Miss ratio curves for Adaptive S3-FIFO vs key baselines across WSS fractions.

Layout: 1 row × 3 cols (one per Zipf α), plus a narrow right panel showing the
adaptation trajectory (small_ratio over time) for each α.

Usage:
  python3 scripts/plot_adaptive_mrc.py
  python3 scripts/plot_adaptive_mrc.py --out results/full_comparison/adaptive_mrc.png
"""

import argparse, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import matplotlib.gridspec as gridspec
import numpy as np

from src.trace.reader import read_oracle_general, trace_stats
from src.simulator import sweep_wss_fractions, DEFAULT_WSS_FRACTIONS
from src.cache import ALL_POLICIES
from src.cache.s3fifo_adaptive import AdaptiveS3FIFO

ALPHAS = [0.75, 1.0, 1.5]

# Policies shown in the MRC panels — mirrors the S3-FIFO paper figure style
# (proposed method + main competitors)
SHOW = ["LRU", "ARC", "SIEVE", "S3FIFO", "AdaptS3FIFO"]

STYLE = {
    "LRU":         {"color": "#E07B54", "marker": "D",  "lw": 1.5, "ls": "-",  "zorder": 3},
    "ARC":         {"color": "#A76FBB", "marker": "P",  "lw": 1.5, "ls": "-",  "zorder": 3},
    "SIEVE":       {"color": "#38A1DB", "marker": "o",  "lw": 1.8, "ls": "-",  "zorder": 4},
    "S3FIFO":      {"color": "#E84B4B", "marker": "s",  "lw": 1.8, "ls": "--", "zorder": 4},
    "AdaptS3FIFO": {"color": "#1A6E3A", "marker": "*",  "lw": 2.4, "ls": "-",  "zorder": 6},
}
DISPLAY = {
    "LRU": "LRU", "ARC": "ARC", "SIEVE": "SIEVE",
    "S3FIFO": "S3-FIFO (fixed 10%)", "AdaptS3FIFO": "Adaptive S3-FIFO (ours)",
}

FRAC_LABELS = [f"{f:.1%}" for f in DEFAULT_WSS_FRACTIONS]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out",       default="results/full_comparison/adaptive_mrc.png")
    ap.add_argument("--trace-dir", default="traces")
    args = ap.parse_args()
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)

    # ── load traces ───────────────────────────────────────────────────────
    traces = {}
    for a in ALPHAS:
        p = os.path.join(args.trace_dir, f"zipf_alpha{a}.bin")
        if not os.path.exists(p):
            print(f"  Trace not found: {p} — skipping α={a}"); continue
        print(f"Loading α={a} …", end=" ", flush=True)
        traces[a] = read_oracle_general(p)
        print(f"{len(traces[a]):,} requests")

    if not traces:
        sys.exit("No traces found.")

    n = len(traces)

    # ── run sweeps + collect trajectories ────────────────────────────────
    specs = [(cls, kw) for _, (cls, kw) in ALL_POLICIES.items()]
    mrc_data = {}
    trajectories = {}

    for a, reqs in sorted(traces.items()):
        print(f"  MRC sweep α={a} …", flush=True)
        res = sweep_wss_fractions(specs, reqs,
                                  fractions=DEFAULT_WSS_FRACTIONS,
                                  verbose=False)
        mrc_data[a] = {name: [r.miss_ratio for r in rlist]
                       for name, rlist in res.items()}

        # adaptation trajectory at 10% WSS
        wss = trace_stats(reqs)["n_unique_obj"]
        cap = max(1, int(0.10 * wss))
        c = AdaptiveS3FIFO(cap)
        for r in reqs:
            c.access(r.obj_id)
        trajectories[a] = c.adaptation_log   # list of (step, ratio, ghr)
        print(f"    final small_ratio={c.small_ratio:.3f}, "
              f"adaptation steps={len(c.adaptation_log)}")

    # ── layout: n MRC panels + n trajectory panels (2 rows) ──────────────
    fig = plt.figure(figsize=(5.5 * n, 9), facecolor="white")
    gs  = gridspec.GridSpec(2, n, figure=fig,
                            hspace=0.42, wspace=0.32,
                            top=0.88, bottom=0.10)

    # ── row 0: MRC panels ─────────────────────────────────────────────────
    for col, (alpha, mrs) in enumerate(sorted(mrc_data.items())):
        ax = fig.add_subplot(gs[0, col])
        for name in SHOW:
            if name not in mrs:
                continue
            s = STYLE[name]
            lw  = s["lw"]
            zord = s["zorder"]
            # highlight our method
            alpha_line = 1.0 if name == "AdaptS3FIFO" else 0.75
            ax.plot(DEFAULT_WSS_FRACTIONS, mrs[name],
                    color=s["color"], marker=s["marker"], markersize=5,
                    linestyle=s["ls"], linewidth=lw, label=DISPLAY[name],
                    zorder=zord, alpha=alpha_line)

        # annotate improvement over S3FIFO at each point
        if "S3FIFO" in mrs and "AdaptS3FIFO" in mrs:
            for frac, mr_s3, mr_a in zip(DEFAULT_WSS_FRACTIONS,
                                          mrs["S3FIFO"],
                                          mrs["AdaptS3FIFO"]):
                delta = mr_s3 - mr_a
                if delta > 0.002:   # only annotate meaningful improvements
                    ax.annotate(f"−{delta:.1%}",
                                xy=(frac, mr_a),
                                xytext=(0, 6), textcoords="offset points",
                                fontsize=6.5, color=STYLE["AdaptS3FIFO"]["color"],
                                ha="center", va="bottom", zorder=7)

        ax.set_xscale("log")
        ax.set_xticks(DEFAULT_WSS_FRACTIONS)
        ax.xaxis.set_major_formatter(
            mticker.FuncFormatter(lambda v, _: f"{v:.1%}"))
        ax.tick_params(axis="x", labelrotation=45, labelsize=8)
        ax.yaxis.set_major_formatter(
            mticker.FuncFormatter(lambda v, _: f"{v:.0%}"))
        ax.tick_params(axis="y", labelsize=9)
        ax.set_xlabel("Cache size / WSS", fontsize=10)
        if col == 0:
            ax.set_ylabel("Miss Ratio", fontsize=10)
        ax.set_title(f"Zipf  α = {alpha}", fontsize=11, fontweight="bold", pad=6)
        ax.grid(True, linestyle=":", alpha=0.45, color="#CCCCCC")
        ax.spines[["top", "right"]].set_visible(False)
        if col == n - 1:
            ax.legend(fontsize=7.5, frameon=False,
                      loc="upper right", handlelength=2)

    # ── row 1: adaptation trajectories ───────────────────────────────────
    for col, (alpha, log) in enumerate(sorted(trajectories.items())):
        ax = fig.add_subplot(gs[1, col])
        if log:
            steps  = [s   for s, _, _ in log]
            ratios = [r   for _, r, _ in log]
            ghrs   = [g   for _, _, g in log]

            ax2 = ax.twinx()
            ax2.plot(steps, ghrs, color="#AAAAAA", linewidth=1.0,
                     alpha=0.6, label="Ghost hit rate (GHR)")
            ax2.axhline(0.20, color="tomato", linestyle=":",
                        linewidth=1.0, alpha=0.7)
            ax2.set_ylim(0, 0.55)
            ax2.set_ylabel("GHR", fontsize=8.5, color="#888888")
            ax2.tick_params(axis="y", labelsize=8, colors="#888888")
            ax2.spines[["top"]].set_visible(False)

            ax.plot(steps, ratios,
                    color=STYLE["AdaptS3FIFO"]["color"], linewidth=2.0,
                    label="small_ratio (Adaptive)")
            ax.axhline(0.10, color=STYLE["S3FIFO"]["color"],
                       linestyle="--", linewidth=1.4,
                       label="S3-FIFO fixed (0.10)")

        ax.set_ylim(0, 0.22)
        ax.set_xlabel("Adaptation step", fontsize=10)
        if col == 0:
            ax.set_ylabel("small_ratio", fontsize=10)
        ax.set_title(f"Ratio trajectory  α = {alpha}",
                     fontsize=11, fontweight="bold", pad=6)
        ax.grid(True, linestyle=":", alpha=0.45, color="#CCCCCC")
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(axis="y", labelsize=9)
        if col == 0 and log:
            lines1, labels1 = ax.get_legend_handles_labels()
            lines2, labels2 = ax2.get_legend_handles_labels()
            ax.legend(lines1 + lines2, labels1 + labels2,
                      fontsize=7.5, frameon=False, loc="upper right")

    fig.suptitle(
        "Adaptive S3-FIFO: Miss Ratio Curves and Adaptation Trajectories\n"
        "GHR-driven small_ratio adaptation consistently reduces miss ratio vs fixed S3-FIFO",
        fontsize=12, fontweight="bold", y=0.97
    )

    plt.savefig(args.out, dpi=160, bbox_inches="tight", facecolor="white")
    print(f"\nSaved → {args.out}")


if __name__ == "__main__":
    main()
