"""Compare guest timer stages to source-side WSL and receive-side Windows timestamps."""

import argparse
import csv
from dataclasses import dataclass
import json
from pathlib import Path
import re
from statistics import median
import sys


SECOND = 1_000_000_000
BOUND = 40_000_000
CLOCKS = ("kvm-clock", "hpet")


def field(path, name):
    return (path / name).read_text(encoding="utf-8").strip()


def tsv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def ms(ns):
    return f"{ns / 1e6:.3f}"


@dataclass
class Trial:
    clock: str
    rep: int
    boot_id: str
    inputs: dict
    wakes: list
    arm_width: int
    ping_cost: int
    ping_gap_error: int
    grouped_pings: int
    grouped_anchors: int
    grouped_wakes: int
    upstream: dict | None


def read_trial(path, clock, rep):
    for name in ("clocksource.txt", "clocksource-after.txt"):
        require(field(path, name) == clock, f"unexpected selected clocksource in {name}")
    require(field(path, "runner-exit.txt") == "0", "probe failed")
    stages = tsv(path / "stages.tsv")
    require(stages, "no parsed expiry-to-handler events")
    guest = tsv(path / "probe.tsv")
    upstream = None
    if (path / "upstream-summary.tsv").exists():
        summary = tsv(path / "upstream-summary.tsv")
        require(len(summary) == 1, "invalid upstream target summary")
        upstream = {key: int(value) for key, value in summary[0].items()}
    kinds = [r["kind"] for r in guest]
    n = len(stages)
    p = 16
    require(kinds == ["ping-pre"] * p + ["arm"] + ["wake"] * n + ["ping-post"] * p,
            "guest calibration, arm or wake sequence incomplete")
    require(upstream is not None or len({r["cpu"] for r in guest}) == 1, "pinned probe changed CPU")
    require({r["pid"] for r in guest} == {field(path, "probe-pid.txt")}, "unexpected probe PID")
    require(all(int(r["before_ns"]) <= int(r["after_ns"]) for r in guest), "inverted guest clock bracket")
    arm = guest[p]
    require(int(arm["before_ns"]) <= int(stages[0]["deadline_ns"]) - SECOND <= int(arm["after_ns"]),
            "first deadline outside observed timer_settime interval")

    raw = tsv(path / "qemu-raw.tsv")
    windows = tsv(path / "host-clock.tsv")
    qpc = json.loads(field(path, "host-clock.json"))
    require(qpc["protocol_ok"] and not qpc["error"] and qpc["platform"] == "Windows" and
            "QueryPerformanceCounter" in qpc["clock"], "missing verified Windows QPC capture")
    sequence = "P" * p + "AB" + "W" * n + "P" * p + "D"
    require(qpc["expected_wake_markers"] == n and qpc["ordering"] == sequence,
            "Windows capture metadata does not match the guest sequence")
    for name, rows in (("WSL", raw), ("Windows", windows)):
        require("".join(r["marker"] for r in rows) == sequence, f"unexpected {name} markers")
    require((path / "port.bin").read_bytes() == sequence.encode("ascii"), "port logfile mismatch")
    require([int(r["index"]) for r in windows] == list(range(1, len(windows) + 1)), "Windows index mismatch")
    lo = [int(r["before_ns"]) for r in raw]
    hi = [int(r["after_ns"]) for r in raw]
    recv = [int(r["host_recv_ns"]) for r in windows]
    queues = [int(r["queue_lower_ns"]) if r["queue_lower_ns"] else None for r in windows]
    require(all(l <= h for l, h in zip(lo, hi)) and all(a <= b for a, b in zip(hi[:-1], lo[1:])),
            "overlapping or inverted WSL write observations")
    require(recv == sorted(recv) and all(q is None or q <= r for q, r in zip(queues, recv)),
            "invalid Windows queue or receive timing")
    a, b = p, p + 1
    wakes = []
    for i, (g, s) in enumerate(zip(guest[p + 1:p + 1 + n], stages), 1):
        w = b + i
        require(int(g["index"]) == int(s["index"]) == i and int(g["overrun"]) == 0 and
                s["pid"] == g["pid"] and s["cpu"] == g["cpu"] and s["app_ns"] == g["before_ns"],
                f"wake {i} does not match probe record")
        ref = i * SECOND
        # Independent time origins cancel. Source endpoints bracket QEMU's synchronous
        # write, while the Windows observations refer to the receiver's own queue.
        raw_low = lo[w] - hi[b] - ref
        raw_high = hi[w] - lo[a] - ref
        raw_mid = (raw_low + raw_high) // 2
        win_mid = recv[w] - (recv[a] + recv[b]) // 2 - ref
        guest_late = int(s["app_late_ns"])
        def stage(key):
            return int(s[key]) if s[key] else ""
        row = {"clocksource": clock, "rep": rep, "index": i, "stage_status": s.get("stage_status", "complete"),
               "guest_deadline_to_expire_ns": int(s["deadline_to_expire_ns"]),
               "guest_expire_to_waking_ns": stage("expire_to_waking_ns"),
               "guest_waking_to_runnable_ns": stage("waking_to_wakeup_ns"),
               "guest_runnable_to_switch_ns": stage("wakeup_to_switch_ns"),
               "guest_switch_to_app_ns": stage("switch_to_app_ns"),
               "guest_handler_late_ns": guest_late,
               "guest_W_io_width_ns": int(g["after_ns"]) - int(g["before_ns"]),
               "raw_marker_low_ns": raw_low, "raw_marker_high_ns": raw_high,
               "raw_marker_mid_ns": raw_mid, "qpc_receipt_late_ns": win_mid,
               "qpc_local_arrival_low_ns": queues[w] - recv[b] - ref if queues[w] is not None else "",
               "qpc_local_arrival_high_ns": recv[w] - queues[a] - ref if queues[a] is not None else "",
               "qpc_W_batch_bytes": int(windows[w]["batch_bytes"]),
               "guest_minus_raw_ns": guest_late - raw_mid, "qpc_minus_raw_ns": win_mid - raw_mid,
               "guest_interwake_ns": "", "raw_interwake_ns": "", "qpc_interwake_ns": ""}
        if i > 1:
            row["guest_interwake_ns"] = int(s["app_ns"]) - int(stages[i - 2]["app_ns"])
            row["raw_interwake_ns"] = (lo[w] + hi[w] - lo[w - 1] - hi[w - 1]) // 2
            row["qpc_interwake_ns"] = recv[w] - recv[w - 1]
        wakes.append(row)

    if upstream is not None:
        require(n == 5 == upstream["signal_count"], "unexpected upstream signal count")
        observed = [int(s["app_ns"]) - upstream["upstream_start_ns"] - i * SECOND
                    for i, s in enumerate(stages, 1)]
        require(max([0, *observed]) == upstream["original_max_ns"] and
                int(any(value < 0 for value in observed)) == upstream["timer_fired_early"],
                "captured handler reads do not reproduce the original upstream checks")
    inputs = dict(line.split("=", 1) for line in field(path, "host-manifest.txt").splitlines())
    for key in ("kernel_sha256", "qemu_sha256", "initramfs_sha256", "shim_sha256"):
        require(re.fullmatch(r"[a-f0-9]{64}", inputs[key]), f"invalid manifest {key}")
    inputs["probe_sha256"] = field(path, "probe.sha256").split()[0]
    require(re.fullmatch(r"[a-f0-9]{64}", inputs["probe_sha256"]), "invalid probe hash")
    inputs["kernel_release"] = field(path, "kernel-release.txt")
    cmdline = field(path, "kernel-cmdline.txt").split()
    require(inputs["clocksource_request"] == clock and inputs["cmdline"].split() == cmdline,
            "host launch settings do not match guest cmdline")
    requested = [k for k in cmdline if k.startswith("clocksource=")]
    require(requested == [f"clocksource={clock}"] or (not requested and clock == "kvm-clock"),
            "unexpected clocksource request")
    inputs["common_cmdline"] = " ".join(k for k in cmdline if k not in requested)
    ping_indices = [*range(p), *range(b + n + 1, b + n + 1 + p)]
    gap_errors = []
    for start in (0, b + n + 1):
        for k in range(start + 1, start + p):
            gap_errors.append(abs((recv[k] - recv[k - 1]) - (hi[k] - hi[k - 1])))
    return Trial(clock, rep, field(path, "boot-id.txt"), inputs, wakes, hi[b] - lo[a],
                 max(int(r["after_ns"]) - int(r["before_ns"]) for r in guest if r["kind"].startswith("ping")),
                 max(gap_errors), sum(int(windows[k]["batch_bytes"]) > 1 for k in ping_indices),
                 sum(int(windows[k]["batch_bytes"]) > 1 for k in (a, b)),
                 sum(int(windows[k]["batch_bytes"]) > 1 for k in range(b + 1, b + n + 1)), upstream)


def load(root, repetitions):
    trials = []
    for clock in CLOCKS:
        for rep in range(1, repetitions + 1):
            path = root / clock / f"rep{rep}"
            try:
                trials.append(read_trial(path, clock, rep))
            except (OSError, ValueError, KeyError, IndexError) as error:
                raise ValueError(f"{path}: {error}") from error
    require(len({t.boot_id for t in trials}) == len(trials), "boot ID reused")
    require(len({len(t.wakes) for t in trials}) == 1, "different wake counts")
    require(len({t.upstream is None for t in trials}) == 1, "different workload variants")
    keys = ("kernel_sha256", "qemu_sha256", "initramfs_sha256", "probe_sha256", "shim_sha256",
            "kernel_release", "qemu_version", "settings", "common_cmdline")
    for key in keys:
        require(len({t.inputs[key] for t in trials}) == 1, f"input mismatch: {key}")
    return trials


def report(trials):
    lines = ["# Periodic timer trace and external clock comparison", "",
             "One sample is a one-second relative periodic MONOTONIC timer expiration. Guest times use the kernel's exact timer deadline. WSL and Windows use their own elapsed time from the arm markers. All latencies below are milliseconds.", "",
             "| Guest clock | Boot | Wakes | Guest handler median / max | WSL marker median / max | Windows receipt median / max | Guest at least 40 ms late | WSL marker entirely at least 40 ms late | Handler externally bounded below 40 ms |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for t in trials:
        def summary(key):
            values = [r[key] for r in t.wakes]
            return f"{ms(median(values))} / {ms(max(values))}"
        lines.append(f"| {t.clock} | {t.rep} | {len(t.wakes)} | {summary('guest_handler_late_ns')} | "
                     f"{summary('raw_marker_mid_ns')} | {summary('qpc_receipt_late_ns')} | "
                     f"{sum(r['guest_handler_late_ns'] >= BOUND for r in t.wakes)} | "
                     f"{sum(r['raw_marker_low_ns'] >= BOUND for r in t.wakes)} | "
                     f"{sum(r['raw_marker_high_ns'] < BOUND for r in t.wakes)} |")
    lines.extend(["", "### Guest stages", "",
                  "For each clocksource the table gives the median, maximum and number of matched observations for each stage. The callback tracepoint records expiry processing. The scheduler switch selects the task to run. The application timestamp is its first MONOTONIC read inside the handler. Ftrace's text timestamps have microsecond precision. An ambiguous scheduler join leaves the affected fields blank in the wake table.", "",
                  "| Guest clock | Deadline to expiry | Expiry to waking | Waking to runnable | Runnable to switch | Switch to handler | Already at least 40 ms late at expiry / late handlers |",
                  "|---|---:|---:|---:|---:|---:|---:|"])
    for clock in CLOCKS:
        rows = [r for t in trials if t.clock == clock for r in t.wakes]
        stages = []
        for key in ("guest_deadline_to_expire_ns", "guest_expire_to_waking_ns", "guest_waking_to_runnable_ns",
                    "guest_runnable_to_switch_ns", "guest_switch_to_app_ns"):
            values = [r[key] for r in rows if r[key] != ""]
            stages.append(f"{ms(median(values))} / {ms(max(values))} (n={len(values)})" if values else "n/a")
        late = [r for r in rows if r["guest_handler_late_ns"] >= BOUND]
        lines.append("| " + " | ".join([clock, *stages,
                     f"{sum(r['guest_deadline_to_expire_ns'] >= BOUND for r in late)} / {len(late)}"]) + " |")
    lines.extend(["", "### Cadence in each clock domain", "",
                  "The intended interval is 1,000 ms. Each row shows the median spacing between adjacent observed wakes, plus the final wake's cumulative lateness relative to arming. The raw and QPC intervals use marker times. A series of slightly long intervals can accumulate a large endpoint displacement.", "",
                  "| Guest clock | Boot | Guest interval | WSL interval | Windows interval | Final guest lateness | Final WSL marker lateness | Final Windows receipt lateness |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"])
    for t in trials:
        intervals = []
        for key in ("guest_interwake_ns", "raw_interwake_ns", "qpc_interwake_ns"):
            values = [r[key] for r in t.wakes if r[key] != ""]
            intervals.append(ms(median(values)) if values else "n/a")
        last = t.wakes[-1]
        lines.append("| " + " | ".join([t.clock, str(t.rep), *intervals, ms(last["guest_handler_late_ns"]),
                     ms(last["raw_marker_mid_ns"]), ms(last["qpc_receipt_late_ns"])]) + " |")
    lines.extend(["", "### Transport checks", "",
                  "| Guest clock | Boot | WSL arm bracket | Max guest ping port cost | Max Windows vs WSL ping-gap difference | Grouped Windows ping / arm / wake markers | Max absolute Windows vs WSL wake difference |",
                  "|---|---:|---:|---:|---:|---:|---:|"])
    for t in trials:
        delta = max(abs(r["qpc_minus_raw_ns"]) for r in t.wakes)
        lines.append(f"| {t.clock} | {t.rep} | {ms(t.arm_width)} | {ms(t.ping_cost)} | "
                     f"{ms(t.ping_gap_error)} | {t.grouped_pings} / {t.grouped_anchors} / "
                     f"{t.grouped_wakes} | {ms(delta)} |")
    lines.extend(["", "WSL CLOCK_MONOTONIC_RAW brackets the host QEMU marker write. Windows QPC timestamps receipt of that same byte. Each wake's external reference is its ordinal times one second after arming. The WSL range uses the full A/B arm bracket and the before/after write bracket for W. Its midpoint is used in the table. Windows uses the midpoint of arm-marker receipt times. A grouped byte shares its host receipt time with other bytes.", "",
                  "The high end of the WSL bracket also bounds elapsed time until handler entry from above. The arm event follows A and the handler enters before QEMU observes W. A bracket ending below 40 ms establishes that the handler met the external bound. The low end bounds only the marker observation. A stall between handler entry and QEMU handling the port output can increase this value. W follows one guest clock read. Windows adds transport and receiver scheduling. Ping measurements characterize sampled overhead and arrival jitter. These clocks are outside the guest but run on the same physical host.", "",
                  ])
    if trials[0].upstream is None:
        lines.append("The single-threaded probe pins itself to one vCPU. It uses a signal handler "
                     "and waits in sigsuspend. The original selftest uses a different wait loop.")
    else:
        lines.extend(["The instrumented upstream target retains the original sleep(1) wait loop and CPU affinity. "
                      "The original maximum uses its own start_time read. Each value below matched "
                      "a reconstruction from the captured handler reads. The stage and external elapsed results above use the actual timer arm.",
                      "", "| Guest clock | Boot | Original maximum, ms | Early signal detected |", "|---|---:|---:|---|"])
        for t in trials:
            lines.append(f"| {t.clock} | {t.rep} | {ms(t.upstream['original_max_ns'])} | "
                         f"{'yes' if t.upstream['timer_fired_early'] else 'no'} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--per-wake", type=Path)
    args = parser.parse_args()
    try:
        require(args.repetitions >= 1, "repetitions must be positive")
        trials = load(args.root, args.repetitions)
        if args.per_wake:
            with args.per_wake.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, trials[0].wakes[0], delimiter="\t", lineterminator="\n")
                writer.writeheader()
                for trial in trials:
                    writer.writerows(trial.wakes)
        print(report(trials))
    except (OSError, ValueError, KeyError, IndexError) as error:
        parser.exit(1, f"Trace comparison failed: {error}\n")


if __name__ == "__main__":
    main()
