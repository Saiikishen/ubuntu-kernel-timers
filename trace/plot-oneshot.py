"""Visualize the paired one-shot experiment. Matplotlib is optional for analysis."""
import argparse
import csv
from pathlib import Path
from statistics import median
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MultipleLocator

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("root", type=Path)
root = p.parse_args().root
with (root / "cases.tsv").open(newline="") as f:
    rows = list(csv.DictReader(f, delimiter="\t"))
colors = {"baseline": "#146789", "custom": "#C14F17"}
ink = "#142D40"
plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": ink, "axes.labelcolor": ink,
                     "xtick.color": ink, "ytick.color": ink, "font.size": 10.5})
fig, (a, b) = plt.subplots(1, 2, figsize=(13.4, 6.8), sharey=True, gridspec_kw={"width_ratios": [1.04, 1]})
fig.subplots_adjust(left=.07, right=.97, top=.755, bottom=.235, wspace=.11)
fig.text(.06, .922, "One-shot timer delays under KVM", weight="bold", fontsize=21)
fig.text(.06, .866, "Each dot represents one 1-second timer. The kernel selftest fails at 40 ms of excess delay.",
         fontsize=12, color="#425A6B")
for ax in (a, b):
    ax.spines[:].set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#DEE7EA", lw=.7)
    ax.axhline(40, color="#96514A", ls=(0, (4, 3)), linewidth=1.2)
    ax.tick_params(length=0, pad=6)
    ax.set_ylim(-4, max(105, max(int(r["late_ns"])/1e6 for r in rows) + 6))
    ax.yaxis.set_major_locator(MultipleLocator(20))
a.set_title("Observed delay by guest tick mode", loc="left", weight="bold", fontsize=13, pad=14)
a.set_ylabel("Guest-reported excess delay (ms)", labelpad=12)
a.set_xlim(-.65, 3.65)
a.axvline(1.5, color="#CFDBDF", linewidth=1)
a.axvspan(1.51, 3.65, color="#F5F8F9", zorder=0)
labels = []
for i in range(4):
    modes = (("default", "plain"), ("periodic",))[i//2]
    variant = ("baseline", "custom")[i%2]
    ys = [int(r["late_ns"])/1e6 for r in rows if r["treatment"] in modes and r["guest"] == variant]
    xs = [i + .46 * (((k*0.618034) % 1) - .5) for k in range(len(ys))]
    a.scatter(xs, ys, color=colors[variant], alpha=.72, s=25, linewidths=.5, edgecolors="white")
    a.plot([i-.29, i+.29], [median(ys)]*2, color=ink, lw=1.8, zorder=4)
    label = "Stock" if i%2 == 0 else "Custom"
    labels.append(f"{label}\n{sum(y>=40 for y in ys)}/{len(ys)} failed")
a.set_xticks(range(4), labels)
for x, label in ((.5, "Default"), (2.5, "Periodic tick (nohz=off)")):
    a.text(x, -.215, label, ha="center", transform=a.get_xaxis_transform(), weight="bold")
b.set_title("Last KVM countdown in default boots", loc="left", weight="bold", fontsize=13, pad=14)
b.set_xlim(-25, 1030)
b.set_xlabel("Final countdown on WSL MONOTONIC (ms)", labelpad=13)
b.plot([0, 1000], [0, 1000/11], linestyle="--", color="#536773", lw=1.5, zorder=1)
b.text(460, 12, "440 ms", ha="left", fontsize=10, color="#596B79")
b.plot([440, 440], [0, 40], lw=1, ls=":", color="#7E8F9A")
for variant in colors:
    for stable in (True, False):
        use = [r for r in rows if r["treatment"] == "default" and r["guest"] == variant
               and r["lapic"] == "candidate" and (r["stable_tick_us"] == "9167") == stable]
        b.scatter([int(r["final_mono_ns"])/1e6 for r in use], [int(r["late_ns"])/1e6 for r in use],
                  color=colors[variant] if stable else "white", s=30, alpha=.85,
                  edgecolors=colors[variant], linewidth=1.2, zorder=3)
fig.legend(handles=[Line2D([], [], marker="o", ls="", color=colors[k], label=n)
                    for k, n in (("baseline", "Stock"), ("custom", "Custom"))] +
           [Line2D([], [], lw=2, color=ink, label="Median"),
            Line2D([], [], lw=1.5, color="#536773", ls="--", label="Predicted at 916.7 ms per raw second")],
           frameon=False, ncol=4, loc="lower left", bbox_to_anchor=(.055, .04), fontsize=10)
fig.text(.065, .023, "Right panel includes only unambiguous host matches. Hollow points lack a stable 9,167 µs tick during the countdown.",
         fontsize=9.5, color="#475F70")
fig.savefig(root / "oneshot.png", dpi=145, facecolor="white")
