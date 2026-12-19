"""Compare the observed host timer interval with guest callback lateness."""

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt


def plot(root):
    fig, ax = plt.subplots(figsize=(8.2, 5.1))
    ax.plot([0, 95], [0, 95], color="#999999", lw=1.1, label="Equal delays")
    ax.axhline(40, ls=":", lw=1.2, color="#666666")
    ax.text(2, 41.8, "40 ms selftest limit", fontsize=9, color="#555555")
    for n, color, marker in ((1, "#126A95", "o"), (2, "#B84B13", "s"), (3, "#218253", "^")):
        with (root / "programmed" / f"rep{n}" / "delivery-wakes.tsv").open(newline="") as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        if len(rows) != 5 or any(r["guest_programming_match"] != "paired" for r in rows):
            raise ValueError(f"Boot {n} requires all five source-to-host timer matches")
        excess = [(int(r["host_lapic_observed_program_to_fire_raw_ns"])
                   - int(r["guest_requested_interval_ns"])) / 1e6 for r in rows]
        late = [int(r["guest_deadline_to_callback_ns"]) / 1e6 for r in rows]
        ax.scatter(excess, late, s=55, color=color, marker=marker, label=f"Boot {n}", zorder=3)
    ax.set(xlim=(-2, 96), ylim=(-2, 96), xlabel="Host timer elapsed time minus guest-requested interval (ms)",
           ylabel="Guest callback lateness (ms)")
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(color="#dddddd", lw=.6)
    ax.set_axisbelow(True)
    ax.legend(loc="lower right", frameon=False)
    fig.suptitle("Where the timer delay accumulated", x=.105, y=.96, ha="left",
                 fontsize=17, fontweight="bold")
    fig.text(.105, .875, "One dot per periodic signal. The host measures the countdown on WSL's raw clock.",
             fontsize=9)
    fig.subplots_adjust(left=.105, bottom=.145, top=.82, right=.98)
    fig.savefig(root / "timer-delay.png", dpi=155, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    plot(parser.parse_args().root)
