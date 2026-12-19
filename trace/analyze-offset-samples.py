"""Classify changes in a bracketed WSL/Hyper-V clock capture."""
import argparse
import csv
from itertools import groupby
import json
from pathlib import Path
from statistics import median


def midpoint(row, name):
    return (row[name + "_before_ns"] + row[name + "_after_ns"]) // 2


def epoch_samples(path):
    records = []
    failures = 0
    total = 0
    with path.open() as stream:
        for _, trials in groupby(csv.DictReader(stream, delimiter="\t"), key=lambda r: r["epoch"]):
            usable = []
            for trial in trials:
                total += 1
                if int(trial["errno"]):
                    failures += 1
                    continue
                row = {k: int(v) for k, v in trial.items()}
                row["width"] = row["raw_after_ns"] - row["raw_before_ns"]
                usable.append(row)
            if usable:
                row = min(usable, key=lambda r: r["width"])
                row.update({k: midpoint(row, k) for k in ("raw", "mono", "real")})
                row["offset"] = row["real"] - row["phc_ns"]
                records.append(row)
    return records, total, failures


def plot_offset(directory, records, events):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FormatStrFormatter

    first_raw = records[0]["raw"]
    seconds = [(r["raw"] - first_raw) / 10**9 for r in records]
    offset_s = [r["offset"] / 10**9 for r in records]
    fig, (offset, tick) = plt.subplots(2, 1, figsize=(10, 5.6), sharex=True,
                                       gridspec_kw={"height_ratios": [3, 1]})
    fig.subplots_adjust(left=.13, right=.97, top=.82, bottom=.14, hspace=.16)
    fig.text(.13, .95, "WSL wall clock against the Hyper-V clock", fontsize=18,
             fontweight="bold", va="top")
    fig.text(.13, .879, "Positive values mean WSL is ahead. Dots mark forward steps in WSL wall time.",
             fontsize=10, color="#344854")
    offset.axhline(0, color="#646e78", lw=.8)
    # Break the line at missing intervals so the plot never fills in unseen data.
    gaps = {e[1] for e in events if "sampling-gap" in e[-1]}
    breaks = [0] + [i for i, r in enumerate(records) if r["epoch"] in gaps] + [len(records)]
    for start, end in zip(breaks, breaks[1:]):
        offset.plot(seconds[start:end], offset_s[start:end], color="#176885", lw=1.8)
        tick.step(seconds[start:end], [r["tick_us"] for r in records[start:end]],
                  where="post", color="#45596a", lw=1.4)
    jumps = [e for e in events if "wall-minus-monotonic" in e[-1] and e[6] > 0]
    if jumps:
        jump_s = [(e[3] - first_raw) / 10**9 for e in jumps]
        offset.scatter(jump_s, [e[5] / 10**9 for e in jumps], s=25, zorder=3,
                       facecolor="#a83b18", edgecolor="white", linewidth=.6)
    offset.set_ylabel("WSL − Hyper-V (s)")
    offset.yaxis.set_major_formatter(FormatStrFormatter("%+.1f"))
    tick.set_ylabel("Tick (µs)")
    tick.set_yticks(sorted({r["tick_us"] for r in records}) if len({r["tick_us"] for r in records}) <= 5
                    else tick.get_yticks())
    tick.margins(y=.2)
    tick.set_xlabel("Elapsed CLOCK_MONOTONIC_RAW time (s)")
    tick.set_xlim(seconds[0], seconds[-1])
    for axis in (offset, tick):
        axis.spines[["right", "top"]].set_visible(False)
        axis.grid(axis="y", alpha=.18)
    fig.savefig(directory / "offset.png", dpi=155)
    plt.close(fig)


def analyze(directory, threshold_ns, plot=False):
    records, trials, failures = epoch_samples(directory / "samples.tsv")
    if len(records) < 2:
        raise ValueError("at least two epochs containing PHC readings are required")
    metadata = json.loads((directory / "metadata.json").read_text())
    gap_limit_ns = 3 * 10**9 / metadata["hz"]
    good = {}
    events = []
    gaps = 0
    threshold_uncertain = 0
    for before, after in zip(records, records[1:]):
        raw = after["raw"] - before["raw"]
        mono = after["mono"] - before["mono"]
        wall = after["real"] - before["real"]
        phc = after["phc_ns"] - before["phc_ns"]
        tick, freq = before["tick_us"], before["freq_scaled_ppm"]
        # If an adjustment changed inside the bracket, either endpoint's rate
        # could have applied for most of the interval.
        rates = [r["tick_us"] * metadata["user_hz"] - 10**6 + r["freq_scaled_ppm"] / 65536
                 for r in (before, after)]
        expected = sorted(round(raw * rate / 10**6) for rate in rates)
        wall_step = wall - mono
        phc_shift = phc - raw
        observed = mono - raw
        mono_residual = observed - min(max(observed, expected[0]), expected[1])
        width = before["width"] + after["width"]
        limit = threshold_ns + width
        labels = []
        if abs(wall_step) > limit:
            labels.append("wall-minus-monotonic")
        if abs(phc_shift) > limit:
            labels.append("phc-minus-raw")
        if abs(mono_residual) > limit:
            labels.append("monotonic-rate-residual")
        is_gap = raw > gap_limit_ns
        gaps += int(is_gap)
        threshold_uncertain += int(width >= threshold_ns)
        if labels or is_gap:
            if is_gap:
                labels.append("sampling-gap")
            events.append((before["epoch"], after["epoch"], before["raw"], after["raw"],
                           before["offset"], after["offset"], wall_step, phc_shift,
                           mono_residual, width, ",".join(labels)))
        elif (tick, freq) == (after["tick_us"], after["freq_scaled_ppm"]):
            sums = good.setdefault((tick, freq), [0, 0, 0, 0])
            sums[0] += 1
            sums[1] += raw
            sums[2] += wall - phc
            sums[3] += phc - raw
    first, last = records[0], records[-1]
    widths = sorted(r["width"] for r in records)
    stats = dict(trials=trials, failed_reads=failures, valid_epochs=len(records),
                 missing_or_all_failed_epochs=last["epoch"] - first["epoch"] + 1 - len(records),
                 first_raw_ns=first["raw"], last_raw_ns=last["raw"],
                 first_offset_ns=first["offset"], last_offset_ns=last["offset"],
                 min_offset_ns=min(r["offset"] for r in records), max_offset_ns=max(r["offset"] for r in records),
                 median_bracket_ns=median(widths), max_bracket_ns=max(widths),
                 event_threshold_ns=threshold_ns, gaps_over_three_periods=gaps,
                 intervals_with_width_at_least_threshold=threshold_uncertain,
                 largest_gap_ns=max(b["raw"] - a["raw"] for a, b in zip(records, records[1:])),
                 events_or_gaps=len(events), steady_intervals=[])
    for (tick, freq), (count, raw, off, phc_raw) in sorted(good.items()):
        stats["steady_intervals"].append(dict(tick_us=tick, freq_scaled_ppm=freq, intervals=count,
                                             elapsed_raw_ns=raw, offset_rate_ms_per_s=1000 * off / raw,
                                             phc_minus_raw_rate_ms_per_s=1000 * phc_raw / raw))
    with (directory / "events.tsv").open("w", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow("before_epoch after_epoch before_raw_ns after_raw_ns before_offset_ns after_offset_ns wall_minus_mono_change_ns phc_minus_raw_change_ns mono_rate_residual_ns combined_bracket_width_ns flags".split())
        writer.writerows(events)
    (directory / "summary.json").write_text(json.dumps(stats, indent=2) + "\n")
    if plot:
        plot_offset(directory, records, events)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--threshold-ms", type=float, default=5)
    parser.add_argument("--plot", action="store_true", help="also render offset.png (requires Matplotlib)")
    args = parser.parse_args()
    if args.threshold_ms <= 0:
        parser.error("threshold-ms must be positive")
    analyze(args.directory, round(args.threshold_ms * 10**6), args.plot)
