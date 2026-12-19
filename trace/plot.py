"""Plot individual guest readings and independently bracketed userspace observations."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    runs = defaultdict(list)
    with args.input.open(newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            runs[row["clocksource"], int(row["rep"])].append(row)
    fig, axes = plt.subplots(2, 3, figsize=(10.5, 6.8), sharex=True, sharey="row")
    for i, clock in enumerate(("kvm-clock", "hpet")):
        for j in range(3):
            ax = axes[i, j]
            rows = sorted(runs[clock, j + 1], key=lambda r: int(r["index"]))
            x = [int(r["index"]) for r in rows]
            if x != [1, 2, 3, 4, 5]:
                raise ValueError(f"{clock}, boot {j + 1}: incomplete upstream signal series")
            def milliseconds(name):
                return [int(r[name]) / 1e6 for r in rows]
            low, high = milliseconds("host_store_late_low_ns"), milliseconds("host_store_late_high_ns")
            mid = [(a + b) / 2 for a, b in zip(low, high)]
            ax.axhline(40, ls=":", color="#626870", lw=1.2)
            ax.errorbar(x, mid, yerr=[[m - a for m, a in zip(mid, low)],
                                     [b - m for m, b in zip(mid, high)]],
                        color="#006397", marker="o", mfc="white", lw=1.6, capsize=2, ms=7)
            ax.plot(x, milliseconds("guest_handler_late_ns"), color="#B44700",
                    marker="x", ls="--", lw=1.35, ms=5, zorder=4)
            ax.set_xticks(x)
            ax.grid(axis="y", color="#dddddd", lw=.65)
            ax.spines[["top", "right"]].set_visible(False)
            if i == 0:
                ax.set_title(f"Boot {j + 1}", fontsize=11)
            if j == 0:
                ax.set_ylabel(f"{clock}\nLateness (ms)")
    fig.suptitle("When did the periodic timer handler run?", x=.075, y=.985,
                 ha="left", fontsize=18, fontweight="bold")
    fig.text(.075, .922, "Instrumented Ubuntu set-timer-lat  ·  one-second relative CLOCK_MONOTONIC timer",
             fontsize=10)
    fig.legend(handles=[
        Line2D([], [], color="#006397", marker="o", mfc="white", label="Host-observed handler store (bounds)"),
        Line2D([], [], color="#B44700", marker="x", ls="--", label="Guest handler timestamp"),
        Line2D([], [], color="#626870", ls=":", label="40 ms test limit"),
    ], loc="upper left", bbox_to_anchor=(.064, .90), ncol=3, frameon=False, fontsize=9)
    fig.subplots_adjust(left=.095, right=.98, top=.78, bottom=.155, wspace=.19, hspace=.35)
    fig.text(.52, .085, "Signal number", ha="center", fontsize=10)
    fig.text(.075, .027, "Lateness is relative to the expected schedule from arming. Each row has its own vertical scale.",
             fontsize=9, color="#485663")
    fig.savefig(args.output, dpi=160, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()
