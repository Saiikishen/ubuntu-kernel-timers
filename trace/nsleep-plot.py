"""Plot the one-second nanosleep measurements and the paired idle-tick control."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt

from analyze import tsv


def plot(root, traced):
    fig, (fit, control) = plt.subplots(1, 2, figsize=(10.4, 5.2), gridspec_kw={"wspace": .52})
    fit.plot([0, 100], [0, 100], color="#929292", lw=1, label="Equal values")
    for n, path in enumerate(traced):
        rows = [r for r in tsv(path / "nsleep-countdown-groups.tsv") if r["reconstructed_original_ns"]]
        fit.scatter([int(r["reconstructed_original_ns"]) / 1e6 for r in rows],
                    [int(r["observed_original_ns"]) / 1e6 for r in rows],
                    s=45, marker=("o", "^")[n % 2], color=("#006990", "#358054")[n % 2],
                    label=f"Traced boot {n+1}", zorder=3)
    fit.set(xlim=(0, 100), ylim=(0, 100), xlabel="Mean predicted from KVM timers (ms)",
            ylabel="Original selftest mean excess (ms)", title="Do the timer deadlines explain the result?")
    fit.axhline(40, lw=1, ls=":", color="#666666")
    fit.legend(frameon=False, fontsize=8, loc="lower right")
    for kind, label, color, marker in (("default", "Default", "#006990", "o"),
                                       ("periodic", "Periodic tick", "#BC4C19", "x")):
        rows = [r for r in tsv(root / "controls" / kind / "nsleep-clock-groups.tsv")
                if r["length_ns"] == "1000000000" and r["mode"] == "relative"]
        labels = [r["clock"].removeprefix("CLOCK_").replace("_", " ") for r in rows]
        control.scatter([int(r["upstream_mean_late_ns"]) / 1e6 for r in rows], labels,
                        s=48, color=color, marker=marker, label=label, zorder=3)
    control.axvline(40, lw=1, ls=":", color="#666666", label="40 ms limit")
    control.set(xlabel="Relative one-second sleep, mean excess (ms)", title="What changed with periodic ticks?")
    control.tick_params(axis="y", labelsize=8)
    control.invert_yaxis()
    control.legend(loc="upper center", bbox_to_anchor=(.5, -.20), ncol=3, frameon=False, fontsize=8)
    for ax in (fit, control):
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(color="#dddddd", lw=.6)
        ax.set_axisbelow(True)
        ax.title.set_fontsize(10.5)
    fig.suptitle("Nanosleep latency under nested KVM", fontsize=16, fontweight="bold",
                 x=.08, ha="left", y=.97)
    fig.text(.08, .865, "Each measurement averages ten sleeps. The guest kernel and KVM accelerator are fixed.",
             fontsize=9)
    fig.subplots_adjust(left=.08, right=.98, bottom=.23, top=.75)
    fig.savefig(root / "nsleep-latency.png", dpi=160, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("traced", nargs="+", type=Path)
    args = parser.parse_args()
    plot(args.root, args.traced)
