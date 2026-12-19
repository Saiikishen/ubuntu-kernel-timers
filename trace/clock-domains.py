"""Compare same-run WSL clock progression against Windows QPC marker receipts."""
import argparse
from bisect import bisect_left, bisect_right
import csv
import json
from pathlib import Path
from statistics import median


def rows(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def discipline(directory):
    snapshots = directory / "host-discipline.tsv"
    states = {r["phase"]: f'{r["tick_us"]} / {r["freq_scaled_ppm"]}'
              for r in rows(snapshots)} if snapshots.exists() else {}
    series = rows(directory / "host-clock-pairs.tsv")
    markers = rows(directory / "qemu-raw.tsv")
    arm = next(int(r["before_ns"]) for r in markers if r["marker"] == "A")
    end = max(int(r["after_ns"]) for r in markers if r["marker"] == "W")
    summary = "sampling unavailable"
    if series and "tick_us" in series[0]:
        inside = [r for r in series if arm <= int(r["raw_after_ns"])
                  and int(r["timex_raw_after_ns"]) <= end]
        if not inside:
            raise ValueError("no clock-discipline samples during target")
        intervals = []
        prior = None
        for r in inside:
            setting = (r["tick_us"], r["freq_scaled_ppm"])
            at_ms = (int(r["timex_raw_after_ns"]) - arm) / 1e6
            if prior != setting:
                intervals.append([setting, at_ms, at_ms, 0])
            intervals[-1][2] = at_ms
            intervals[-1][3] += 1
            prior = setting
        summary = "; ".join(f"{s[0]} / {s[1]} at {a:.0f}..{b:.0f} ms ({n} samples)"
                            for s, a, b, n in intervals)
    return [states.get("before", "unavailable"), summary, states.get("after", "unavailable")]


def span(earlier, later):
    low = later[0] - earlier[1]
    high = later[1] - earlier[0]
    if not 0 < low <= high:
        raise ValueError("overlapping or invalid calibration epochs")
    return low, high


def summarize(directory):
    meta = json.loads((directory / "host-clock.json").read_text())
    if not meta["protocol_ok"] or meta["clock"] != "QueryPerformanceCounter()":
        raise ValueError(f"incomplete Windows QPC stream in {directory}")
    events = rows(directory / "qemu-raw.tsv")
    windows = rows(directory / "host-clock.tsv")
    sequence = "".join(r["marker"] for r in events)
    if sequence != ("P" * 16 + "AB" + "W" * 5 + "P" * 16 + "D") or sequence != meta["ordering"]:
        raise ValueError(f"incomplete source calibration in {directory}")
    if sequence != "".join(r["marker"] for r in windows):
        raise ValueError("Windows/source marker order differs")
    samples = rows(directory / "host-clock-pairs.tsv")
    before = [int(r["raw_before_ns"]) for r in samples]
    after = [int(r["raw_after_ns"]) for r in samples]
    mono = [int(r["mono_ns"]) for r in samples]
    if not all(a <= b for a, b in zip(before, after)) or not all(
            a < b and m < n for a, b, m, n in zip(after, before[1:], mono, mono[1:])):
        raise ValueError("host clock samples overlap or regress")

    def calibrate(index):
        q = windows[index]
        if not q["queue_lower_ns"]:
            return None
        win = int(q["queue_lower_ns"]), int(q["host_recv_ns"])
        r = events[index]
        raw = int(r["before_ns"]), int(r["after_ns"])
        left = bisect_right(after, raw[0]) - 1
        right = bisect_left(before, raw[1])
        if not 0 <= left < right < len(mono):
            raise ValueError("clock-sample coverage does not bracket a calibration marker")
        # Bounds use ordering only. The point estimate linearly interpolates
        # surrounding paired samples and is reported separately.
        a = (before[left] + after[left]) / 2
        b = (before[right] + after[right]) / 2
        fraction = (sum(raw) / 2 - a) / (b - a)
        mono_estimate = mono[left] + fraction * (mono[right] - mono[left])
        return win, raw, (mono[left], mono[right]), mono_estimate

    estimates = [[], []]
    bounds = [[], []]
    for i in range(16):
        p, q = calibrate(i), calibrate(i + 23)
        if p is None or q is None:
            continue
        w0, w1 = span(p[0], q[0])
        receipt_interval = int(windows[i + 23]["host_recv_ns"]) - int(windows[i]["host_recv_ns"])
        for column, j in enumerate((1, 2)):
            low, high = span(p[j], q[j])
            bounds[column].append((1000 * low / w1, 1000 * high / w0))
            value = ((low + high) / 2 if j == 1 else q[3] - p[3])
            estimates[column].append(1000 * value / receipt_interval)
    if not estimates[0]:
        raise ValueError("no paired Windows queue observations")
    row = [str(len(estimates[0]))]
    for est, intervals in zip(estimates, bounds):
        row.extend([f"{median(est):.3f}",
                    f"[{min(v[0] for v in intervals):.3f}, {max(v[1] for v in intervals):.3f}]"])
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trials", type=Path, nargs="+")
    args = parser.parse_args()
    print("# Host clocks during the measured guest workload\n")
    print("Milliseconds per Windows QPC second across matched calibration markers. "
          "Each pre-run marker is paired with the same ordinal after the five signals.\n")
    print("| Trial | Pairs | WSL RAW estimate | WSL RAW bounds | WSL MONOTONIC estimate | WSL MONOTONIC bounds |")
    print("|---|---:|---:|---|---:|---|")
    for trial in args.trials:
        print("| " + " | ".join([f"{trial.parent.name}/{trial.name}", *summarize(trial)]) + " |")
    print("\nEstimates are medians of overlapping marker intervals. WSL RAW brackets each source-side "
          "write. MONOTONIC estimates interpolate adjacent sampled RAW/MONOTONIC pairs. Its wider "
          "bounds use only ordering between those samples. The ranges cover all source measurement "
          "bounds and Windows local-queue arrival bounds across matched pairs. The source write "
          "and Windows receipt are distinct events. Changes in forwarding time between markers "
          "can shift the comparison.")
    print("\n## Clock discipline during capture\n")
    print("The read-only adjtimex query returned tick length in microseconds and frequency in "
          "scaled ppm (65,536 units per ppm). The middle column shows consecutive samples "
          "between arm marker A and the final handler marker W, with times relative to A. "
          "A change can occur between consecutive observations. The outside columns show "
          "separate snapshots near the start and end of host ftrace collection.\n")
    print("| Trial | Before, tick / frequency | Observed during target, tick / frequency | After, tick / frequency |")
    print("|---|---|---|---|")
    for trial in args.trials:
        print("| " + " | ".join([f"{trial.parent.name}/{trial.name}", *discipline(trial)]) + " |")
