"""Plot paired timer-delivery measurements from analyze-repeats.py --clocks-tsv."""

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D


KERNELS = ("baseline", "custom")
ACCELERATORS = ("kvm", "tcg")
BLOCKS = (1, 2, 3)
BOUND_MS = 40
COLORS = ("#0072B2", "#A74E00")
MARKERS = ("o", "^")


def read_latency(path):
    latency = {}
    with path.open(encoding="utf-8", newline="") as source:
        rows = csv.DictReader(source, delimiter="\t")
        required = {"program", "clock", "mode", "interval", "accelerator",
                    "rep", "kernel", "latency_ns"}
        if not required.issubset(rows.fieldnames or []):
            raise ValueError("Input must be the per-clock TSV from analyze-repeats.py")
        for row in rows:
            if (row["program"], row["clock"], row["mode"], row["interval"]) != (
                "set-timer-lat", "CLOCK_MONOTONIC", "RELTIME", "PERIODIC"
            ):
                continue
            key = row["accelerator"], int(row["rep"]), row["kernel"]
            if key in latency:
                raise ValueError(f"Duplicate observation for {key}")
            ns = int(row["latency_ns"])
            if ns < 0:
                raise ValueError(f"Negative maximum latency for {key}")
            latency[key] = ns / 1_000_000

    expected = {(a, b, k) for a in ACCELERATORS for b in BLOCKS for k in KERNELS}
    if latency.keys() != expected:
        raise ValueError(f"Expected the complete paired experiment. "
                         f"Missing {sorted(expected - latency.keys())}, "
                         f"unexpected {sorted(latency.keys() - expected)}")
    return latency


def plot(latency, output):
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 4.9), sharey=True)
    fig.subplots_adjust(left=0.11, right=0.98, top=0.71, bottom=0.18, wspace=0.09)
    fig.text(0.11, 0.935, "Maximum periodic timer delivery latency",
             fontsize=18, weight="bold", color="#182D3A")
    fig.text(0.11, 0.875, "CLOCK_MONOTONIC   ·   relative timer   ·   one-second interval",
             fontsize=10, color="#394F5E")
    ymax = max(BOUND_MS, max(latency.values())) * 1.13
    for label, ax in zip(ACCELERATORS, axes):
        ax.set_title(label.upper(), fontsize=12, weight="bold", loc="left")
        ax.set(xlim=(0.55, 3.45), ylim=(-0.025 * ymax, ymax), xlabel="Paired block")
        ax.set_xticks(BLOCKS)
        ax.set_axisbelow(True)
        ax.grid(axis="y", linewidth=0.6, color="#DCE2E5")
        for spine in ("top", "right", "left"):
            ax.spines[spine].set_visible(False)
        ax.spines["bottom"].set_color("#89979F")
        ax.tick_params(axis="both", length=0, pad=5)
        ax.axhline(BOUND_MS, color="#54616B", linestyle="--", linewidth=1.15)
        for block in BLOCKS:
            x = [block - 0.12, block + 0.12]
            y = [latency[label, block, k] for k in KERNELS]
            ax.plot(x, y, color="#8B989E", linewidth=1.6, zorder=2)
            for px, py, color, marker in zip(x, y, COLORS, MARKERS):
                ax.scatter(px, py, s=66, color=color, marker=marker,
                           edgecolors="white", linewidths=0.75, zorder=3)
    axes[0].set_ylabel("Maximum latency (ms)")
    legend = [Line2D([], [], linestyle="none", marker=m, color=c, label=label)
              for m, c, label in zip(MARKERS, COLORS, ("Stock Ubuntu", "Custom kernel"))]
    legend.append(Line2D([], [], color="#54616B", linestyle="--", label="40 ms test bound"))
    fig.legend(handles=legend, loc="center left", bbox_to_anchor=(0.097, 0.81),
               ncol=3, frameon=False, fontsize=10, handlelength=1.7)
    fig.text(0.11, 0.04, "12 boots in total. Each pair connects the two kernels in one block.",
             fontsize=9, color="#394F5E")
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=180, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clocks_tsv", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        plot(read_latency(args.clocks_tsv), args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
