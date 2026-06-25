"""
Architectural illustration of Adaptive S3-FIFO.
Usage:
  python3 scripts/plot_adaptive_diagram.py
  python3 scripts/plot_adaptive_diagram.py --out results/full_comparison/adaptive_diagram.png
"""

import argparse, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

C_SMALL = "#FDE8C0";  C_MAIN  = "#D6E8F7";  C_GHOST = "#E8E8E8"
C_CTRL  = "#D4EDDA";  C_GREEN = "#27AE60";  C_RED   = "#E74C3C"
C_ADAPT = "#1A6E3A";  C_GRAY  = "#888888";  C_DARK  = "#222222"


def rbox(ax, x, y, w, h, fc, ec="#999", lw=1.4, r=0.07, z=1, a=1.0):
    ax.add_patch(FancyBboxPatch((x, y), w, h,
        boxstyle=f"round,pad=0,rounding_size={r}",
        facecolor=fc, edgecolor=ec, linewidth=lw, zorder=z, alpha=a))


def arr(ax, x0, y0, x1, y1, color=C_DARK, lw=1.5, cs="arc3,rad=0.0", z=5):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
        arrowprops=dict(arrowstyle="-|>", color=color, lw=lw,
                        connectionstyle=cs), zorder=z)


def darr(ax, x0, y0, x1, y1, color=C_ADAPT, lw=1.4, cs="arc3,rad=0.0", z=5):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
        arrowprops=dict(arrowstyle="-|>", color=color, lw=lw,
                        linestyle="dashed", connectionstyle=cs), zorder=z)


def badge(ax, x, y, label, bg, r=0.15, z=7):
    ax.add_patch(plt.Circle((x, y), r, color=bg, zorder=z))
    ax.text(x, y, label, fontsize=8, fontweight="bold",
            color="white", ha="center", va="center", zorder=z+1)


def trash(ax, cx, cy, s=0.22):
    rbox(ax, cx-s*.45, cy-s*.5,  s*.9,  s*.7,  "#BBBBBB", "#888", lw=1.0, r=0.02, z=6)
    rbox(ax, cx-s*.5,  cy+s*.18, s*1.0, s*.18, "#BBBBBB", "#888", lw=1.0, r=0.01, z=6)
    rbox(ax, cx-s*.2,  cy+s*.36, s*.4,  s*.12, "#BBBBBB", "#888", lw=1.0, r=0.01, z=6)
    for dx in [-0.14, 0.0, 0.14]:
        ax.plot([cx+dx*s, cx+dx*s], [cy-s*.42, cy+s*.16],
                color="#888", lw=0.7, zorder=7)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/full_comparison/adaptive_diagram.png")
    args = ap.parse_args()
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)

    W, H = 13.0, 7.2
    fig, ax = plt.subplots(figsize=(W, H))
    ax.set_xlim(0, W);  ax.set_ylim(1.5, H);  ax.axis("off")
    fig.patch.set_facecolor("white")

    # ── Background regions  (y: 1.7 → 6.2) ──────────────────────────────
    rbox(ax, 0.18, 1.7, 3.9, 4.5, C_SMALL, ec="#E6A817", lw=2.0, r=0.18, z=0, a=0.55)
    rbox(ax, 4.22, 1.7, 8.6, 4.5, C_MAIN,  ec="#5B9BD5", lw=2.0, r=0.18, z=0, a=0.45)

    # region labels — clearly above the boxes
    ax.text(0.55, 6.32, "small FIFO queue", fontsize=10.5,
            fontweight="bold", color="#B07800")
    ax.text(6.80, 6.32, "main FIFO queue", fontsize=10.5,
            fontweight="bold", color="#2A70B8")

    # ── Small (S) box  (y: 3.9 → 5.8) ───────────────────────────────────
    rbox(ax, 0.52, 3.9, 3.0, 2.0, "#F5A623", ec="#C07800", lw=2.2, r=0.1, z=2)
    ax.text(2.02, 4.95, "small\nFIFO  (S)", fontsize=11,
            fontweight="bold", color="white", ha="center", va="center", zorder=3)

    # ── Main (M) box  (y: 3.5 → 6.0) ────────────────────────────────────
    rbox(ax, 4.55, 3.5, 5.1, 2.6, "#4A90D9", ec="#2A70B8", lw=2.2, r=0.1, z=2)
    ax.text(7.1, 4.83, "main FIFO queue  (M)", fontsize=11,
            fontweight="bold", color="white", ha="center", va="center", zorder=3)

    # ── Ghost (G) box  (y: 2.65 → 3.55) ─────────────────────────────────
    rbox(ax, 0.52, 2.65, 2.35, 0.9, C_GHOST, ec="#888", lw=1.5, r=0.08, z=2)
    ax.text(1.70, 3.10, "ghost  (G)", fontsize=9.5,
            fontweight="bold", color="#555", ha="center", va="center", zorder=3)

    # ── GHR Controller  (y: 1.82 → 3.28) ────────────────────────────────
    rbox(ax, 4.55, 1.82, 7.85, 1.46, C_CTRL, ec=C_ADAPT, lw=2.0, r=0.1, z=2)
    ax.text(8.48, 3.00, "GHR Adaptation Controller",
            fontsize=10, fontweight="bold", color=C_ADAPT, ha="center", zorder=3)
    ax.text(8.48, 2.64, "every 300 misses  (after 1 000-miss warmup):",
            fontsize=8.2, color="#444", ha="center", style="italic", zorder=3)
    ax.text(8.48, 2.27,
            "if  GHR > 0.20 :   small_ratio  −= 0.01   (min 3%)",
            fontsize=9.2, color=C_ADAPT, ha="center", family="monospace",
            fontweight="bold", zorder=3)
    ax.text(8.48, 1.95,
            "GHR  =  ghost_hits  /  (ghost_hits + cold_misses)",
            fontsize=8.2, color="#555", ha="center", style="italic", zorder=3)

    # ── Dynamic-size note  (y: 1.82 → 2.72) ─────────────────────────────
    rbox(ax, 0.52, 1.82, 2.9, 0.82, "#FFF8E7", ec="#E6A817", lw=1.2, r=0.06, z=2)
    ax.text(1.97, 2.24, "size = small_ratio × C\n(starts 15%,  min 3%)",
            fontsize=7.8, color="#8B6000", ha="center", va="center",
            style="italic", zorder=3)

    # ── Trash cans ────────────────────────────────────────────────────────
    trash(ax, 3.92, 3.22)   # ghost eviction
    trash(ax, 12.45, 5.05)  # main eviction

    # ── Standard S3-FIFO flow ─────────────────────────────────────────────
    # incoming request (enters from top)
    arr(ax, 2.02, 6.95, 2.02, 6.42, lw=2.0, color="#555")
    ax.text(2.20, 7.05, "request", fontsize=9.2, color=C_DARK, va="center")

    # 1a  request → Small  (cold miss)
    arr(ax, 2.02, 6.38, 2.02, 5.92)
    badge(ax, 2.55, 6.18, "1a", C_GREEN)
    ax.text(2.80, 6.10, "cold miss", fontsize=8, color=C_GRAY, style="italic")

    # 1b  request → Main  (ghost hit, arcs right — endpoint below region label)
    arr(ax, 2.02, 6.38, 7.10, 5.88, cs="arc3,rad=-0.22")
    badge(ax, 5.05, 6.62, "1b", C_GREEN)
    ax.text(5.32, 6.75, "ghost hit → main", fontsize=8, color=C_GRAY, style="italic")

    # 2a  Small → Ghost  (freq=0, evict left-down)
    arr(ax, 1.08, 3.9, 1.08, 3.57, color=C_RED)
    badge(ax, 0.60, 3.74, "2a", C_RED)
    ax.text(0.28, 3.55, "freq=0", fontsize=7.5, color=C_RED, ha="center")

    # 2b  Small → Main  (freq>0, promote right)
    arr(ax, 3.02, 4.3, 4.53, 4.65, color=C_GREEN, cs="arc3,rad=-0.18")
    badge(ax, 3.96, 4.26, "2b", C_GREEN)
    ax.text(3.94, 4.02, "freq>0", fontsize=7.5, color=C_GREEN, ha="center")

    # Ghost → trash  (ghost queue full)
    arr(ax, 2.87, 3.10, 3.65, 3.18, color=C_GRAY, lw=1.2)
    ax.text(3.26, 2.96, "ghost full", fontsize=7.2, color=C_GRAY, ha="center")

    # 3b  Main → trash  (freq=0, upper right to trash)
    arr(ax, 9.65, 4.95, 12.18, 5.02, color=C_RED)
    badge(ax, 10.82, 5.08, "3b", C_RED)
    ax.text(10.82, 5.32, "freq=0 → evict",
            fontsize=7.8, color=C_RED, ha="center", va="bottom")

    # 3a  Main → reinsert  (freq>0, curling loop below 3b)
    arr(ax, 9.65, 3.5, 9.65, 4.22, color=C_GREEN, cs="arc3,rad=0.58", z=5)
    badge(ax, 10.35, 3.68, "3a", C_GREEN)
    ax.text(10.55, 3.68, "freq>0 → reinsert",
            fontsize=7.8, color=C_GREEN, va="center")

    # ── Adaptation feedback (dashed green) ────────────────────────────────
    # ghost hits → controller
    darr(ax, 1.65, 2.65, 4.53, 2.48, cs="arc3,rad=0.08")
    ax.text(2.75, 2.72, "ghost hits counted",
            fontsize=7.8, color=C_ADAPT, ha="center", style="italic")

    # cold misses → controller  (taps off bottom-right of main box)
    darr(ax, 9.65, 3.5, 9.65, 3.30, cs="arc3,rad=0.0")
    ax.text(9.85, 3.08, "cold misses counted",
            fontsize=7.8, color=C_ADAPT, ha="left", style="italic")

    # controller → adjust small_ratio
    darr(ax, 4.53, 2.28, 3.45, 2.22, cs="arc3,rad=0.0")
    ax.text(3.95, 2.04, "adjust\nsmall_ratio",
            fontsize=7.8, color=C_ADAPT, ha="center", style="italic")

    fig.subplots_adjust(left=0.01, right=0.99, top=0.985, bottom=0.01)
    plt.savefig(args.out, dpi=180, facecolor="white")
    print(f"Saved → {args.out}")


if __name__ == "__main__":
    main()
