"""Compare each guest nanosleep's hrtimer deadlines with the closing LAPIC request."""

import argparse
from bisect import bisect_left, bisect_right
import csv
from pathlib import Path
import re
import runpy

PARSER = runpy.run_path(str(Path(__file__).with_name("parse-trace.py")))
ATTR = PARSER["attr"]
TRACE_PRECISION = 1000  # guest trace timestamps are printed to microseconds
FIELDS = """seq clock_id mode length_ns iteration status callback callback_cpu start_ns
    irq_entry_ns callback_ns waking_ns callback_base_now_ns
    base_clock soft_base_ns hard_base_ns soft_mono_low_ns soft_mono_high_ns
    hard_mono_low_ns hard_mono_high_ns presample_offset_ns presample_consistent
    clockevent_target_ns lapic_write_ns lapic_count request_minus_hard_low_ns
    request_minus_hard_high_ns request_minus_snapshot_hard_ns target_relation""".split()


def load_offsets(file):
    result = {}
    cpu = clock = None
    for line in file.read_text().splitlines():
        if match := re.fullmatch(r"cpu: (\d+)", line):
            cpu = int(match[1])
        elif match := re.search(r"\.get_time:\s+(\w+)", line):
            clock = match[1]
        elif match := re.search(r"\.offset:\s+(-?\d+) nsecs", line):
            result[cpu, clock] = int(match[1])
    return result


def clock_base(clock_id, mode):
    # Linux hrtimer_init converts relative realtime sleeps to monotonic. The
    # alarm layer instead builds absolute realtime or boottime hrtimers.
    if clock_id == 1 or (clock_id == 0 and mode != "absolute"):
        return "ktime_get"
    return {0: "ktime_get_real", 7: "ktime_get_boottime", 8: "ktime_get_real",
            9: "ktime_get_boottime", 11: "ktime_get_clocktai"}[clock_id]


def preceding(index, array):
    i = bisect_left(array, index)
    return array[i - 1] if i else None


def measure(s, events, times, history, offsets, pid, row):
    if int(s["rc"]) != 0:
        return "syscall_error"
    start_mono = int(s["mono_after_s_ns"])
    end_mono = int(s["mono_before_e_ns"])
    left = bisect_left(times, start_mono - TRACE_PRECISION)
    right = bisect_right(times, end_mono + TRACE_PRECISION)
    indices = range(left, right)
    wakes = [i for i in indices if events[i].name == "sched_waking"
             and int(ATTR(events[i], "pid")) == pid]
    if len(wakes) != 1:
        return "no_unique_wakeup"
    wake_i = wakes[0]
    wake = events[wake_i]
    idx = history[wake.cpu]
    expiry_i = preceding(wake_i, idx["hrtimer_expire_entry"])
    irq_i = preceding(wake_i, idx["local_timer_entry"])
    exit_i = preceding(wake_i, idx["local_timer_exit"])
    next_exit = bisect_right(idx["local_timer_exit"], wake_i)
    if (expiry_i is None or irq_i is None or not left <= irq_i <= expiry_i < wake_i
            or (exit_i is not None and exit_i > irq_i) or next_exit == len(idx["local_timer_exit"])):
        return "no_enclosing_timer_irq"
    expiry = events[expiry_i]
    fn = "alarmtimer_fired" if int(s["clock_id"]) in (8, 9) else "hrtimer_wakeup"
    if ATTR(expiry, "function") != fn:
        return "other_callback_before_wakeup"
    arms = [events[i] for i in range(left, expiry_i) if events[i].name == "hrtimer_start"
            and events[i].pid == pid and ATTR(events[i], "function") == fn]
    if len(arms) != 1 or ATTR(arms[0], "hrtimer") != ATTR(expiry, "hrtimer"):
        return "no_unique_sleep_arm"
    # If the guest masks timer pointers, uniqueness comes from task, observed
    # arm, callback type, sample interval, and the immediate task wakeup.
    arm = arms[0]
    irq = events[irq_i]
    now = int(ATTR(expiry, "now"))
    base = clock_base(int(s["clock_id"]), s["mode"])
    soft = int(ATTR(arm, "softexpires"))
    hard = int(ATTR(arm, "expires"))
    if now < soft or hard < soft:
        return "inconsistent_sleep_expiry"
    row.update(callback=fn, callback_cpu=wake.cpu, start_ns=arm.ns, irq_entry_ns=irq.ns,
               callback_ns=expiry.ns, waking_ns=wake.ns, callback_base_now_ns=now,
               base_clock=base, soft_base_ns=soft, hard_base_ns=hard)
    # Linux 6.8 hrtimer_interrupt reads MONOTONIC after entering this IRQ;
    # __hrtimer_run_queues adds the clock-base offset to form 'now'. The
    # conversion bounds describe the clock base as of this callback.
    offset_lo = now - expiry.ns - TRACE_PRECISION
    offset_hi = now - irq.ns + TRACE_PRECISION
    if base == "ktime_get":
        offset_lo, offset_hi = max(0, offset_lo), min(0, offset_hi)
    else:
        # Same-sample userspace clocks independently bracket the offset.
        # If the intervals disagree, a clock change or bad join is possible.
        switches = [events[i] for i in range(wake_i + 1, right)
                    if events[i].name == "sched_switch" and int(ATTR(events[i], "next_pid")) == pid]
        if len(switches) != 1:
            return "no_unique_dispatch"
        start = int(s["clock_start_ns"])
        end = int(s["clock_end_ns"])
        offset_lo = max(offset_lo, start - arm.ns - TRACE_PRECISION, end - end_mono)
        offset_hi = min(offset_hi, start - start_mono, end - switches[0].ns + TRACE_PRECISION)
    if offset_lo > offset_hi:
        return "inconsistent_clock_offset"
    snapshot = offsets.get((wake.cpu, base))
    consistent = snapshot is not None and offset_lo <= snapshot <= offset_hi
    row.update(soft_mono_low_ns=soft-offset_hi, soft_mono_high_ns=soft-offset_lo,
               hard_mono_low_ns=hard-offset_hi, hard_mono_high_ns=hard-offset_lo,
               presample_offset_ns=snapshot, presample_consistent=int(consistent))
    write_i = preceding(irq_i, idx["lapic_program"])
    request_i = preceding(write_i, idx["clockevent_request"]) if write_i is not None else None
    if request_i is None:
        return "clockevent_source_missing"
    write = events[write_i]
    request = events[request_i]
    if write.ns - request.ns > 500_000 or write.pid != request.pid:
        return "clockevent_source_ambiguous"
    previous_write = preceding(write_i, idx["lapic_program"])
    if previous_write is not None and previous_write > request_i:
        return "clockevent_source_ambiguous"
    target = int(ATTR(request, "expires"))
    residual_low, residual_high = target-hard+offset_lo, target-hard+offset_hi
    if target < soft-offset_hi:
        relation = "before_soft"
    elif residual_low > 0:
        relation = "after_hard"
    elif target >= soft-offset_lo and residual_high <= 0:
        relation = "within_slack"
    else:
        relation = "at_uncertainty_boundary"
    row.update(clockevent_target_ns=target, lapic_write_ns=write.ns, lapic_count=int(ATTR(write, "ticks")),
               request_minus_hard_low_ns=residual_low, request_minus_hard_high_ns=residual_high,
               request_minus_snapshot_hard_ns=target-hard+snapshot if consistent else None,
               target_relation=relation)
    return "paired"


def run(trial):
    if "[mono]" not in (trial / "trace-clock.txt").read_text():
        raise ValueError("expected the mono trace clock")
    stats = re.findall(r"^\s*(?:overrun|commit overrun|dropped events):\s*(\d+)",
                       (trial / "trace-stats.txt").read_text(), re.M)
    if not stats or any(map(int, stats)):
        raise ValueError("guest trace missing or lossy")
    events = PARSER["read_events"](trial / "trace.txt.gz")
    times = [e.ns for e in events]
    if times != sorted(times):
        raise ValueError("guest events out of timestamp order")
    names = ["local_timer_entry", "local_timer_exit", "clockevent_request", "lapic_program", "hrtimer_expire_entry"]
    history = {cpu: {name: [] for name in names} for cpu in {e.cpu for e in events}}
    for i, event in enumerate(events):
        if event.name in names:
            history[event.cpu][event.name].append(i)
    pid = int((trial / "probe-pid.txt").read_text())
    offsets = load_offsets(trial / "guest-timer-list.txt")
    with (trial / "nsleep-samples.tsv").open() as src, (trial / "nsleep-guest-deadlines.tsv").open("w", newline="") as dst:
        writer = csv.DictWriter(dst, FIELDS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for sample in csv.DictReader(src, delimiter="\t"):
            row = {k: sample[k] for k in FIELDS[:5]}
            row["status"] = measure(sample, events, times, history, offsets, pid, row)
            writer.writerow(row)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path, nargs="+")
    for trial in parser.parse_args().trial:
        run(trial)
