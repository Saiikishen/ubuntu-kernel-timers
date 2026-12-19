"""Join the POSIX hrtimer callback to the runnable, on-CPU and handler observations."""

import argparse
import csv
from dataclasses import dataclass
import gzip
from pathlib import Path
import re
import sys


@dataclass
class Event:
    pid: int
    cpu: int
    ns: int
    name: str
    detail: str


LINE = re.compile(
    r"^\s*.*?-(\d+)\s+(?:\(\s*[^)]*\)\s+)?\[(\d+)\]\s+[^:]*?\s+"
    r"(\d+)\.(\d+):\s+(\w+):\s*(.*?)\s*$"
)
FIELDS = (
    "index", "pid", "cpu", "timer", "timer_match", "deadline_ns", "expire_base_now_ns",
    "expire_ns", "waking_ns", "wakeup_ns", "switch_ns", "app_ns", "marker_ns",
    "deadline_to_expire_ns", "expire_to_waking_ns", "waking_to_wakeup_ns",
    "wakeup_to_switch_ns", "switch_to_app_ns", "app_late_ns", "switches_before_marker", "stage_status",
)


def one(items, what):
    selected = list(items)
    if len(selected) != 1:
        raise ValueError(f"expected one {what}; found {len(selected)}")
    return selected[0]


def attr(event, name):
    match = re.search(r"(?:^|\s)" + re.escape(name) + r"=(\S+)", event.detail)
    if not match:
        raise ValueError(f"missing {name} in {event.name}: {event.detail}")
    return match[1]


def dispatch(segment, expiry, pid):
    wakes = [e for e in segment if e.name == "sched_waking" and attr(e, "pid") == str(pid)]
    if not wakes:
        return None, "no_target_waking_after_callback"
    if len(wakes) != 1:
        return None, "multiple_target_wakes_after_callback"
    waking = wakes[0]
    if waking.cpu != expiry.cpu or any(
            e.name == "hrtimer_expire_entry" and e.cpu == expiry.cpu
            for e in segment[:segment.index(waking)]):
        return None, "another_callback_or_cpu_precedes_waking"
    runnable = [e for e in segment if e.name == "sched_wakeup" and attr(e, "pid") == str(pid)]
    switches = [e for e in segment if e.name == "sched_switch" and attr(e, "next_pid") == str(pid)]
    if len(runnable) != 1 or not switches:
        return None, "incomplete_runnable_dispatch_chain"
    # The first dispatch ends the first runnable wait. More preemptions may
    # follow before the task writes its trace marker.
    return (waking, runnable[0], switches[0], len(switches)), "complete"


def read_events(path):
    events = []
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if "LOST" in line and "EVENTS" in line:
                raise ValueError("ftrace reports lost events")
            match = LINE.match(line)
            if not match:
                continue
            pid, cpu, sec, fraction, name, detail = match.groups()
            ns = int(sec) * 10**9 + int(fraction.ljust(9, "0"))
            events.append(Event(int(pid), int(cpu), ns, name, detail))
    return events


def analyse(path):
    def field(name):
        return (path / name).read_text(encoding="utf-8").strip()

    if field("runner-exit.txt") != "0" or "[mono]" not in field("trace-clock.txt"):
        raise ValueError("incomplete probe or unexpected trace clock")
    if field("clocksource.txt") != field("clocksource-after.txt"):
        raise ValueError("guest clocksource changed between snapshots")
    stats = re.findall(r"^\s*(?:overrun|commit overrun|dropped events):\s*(\d+)",
                       field("trace-stats.txt"), re.M)
    if not stats or any(map(int, stats)):
        raise ValueError("ftrace ring buffer loss or missing statistics")
    pid = int(field("probe-pid.txt"))
    with (path / "probe.tsv").open(encoding="utf-8", newline="") as stream:
        observations = list(csv.DictReader(stream, delimiter="\t"))
    arm = one((r for r in observations if r["kind"] == "arm"), "probe arm record")
    wakes = [r for r in observations if r["kind"] == "wake"]
    if not wakes or any(int(r["pid"]) != pid for r in observations):
        raise ValueError("empty probe or PID mismatch")
    events = read_events(path / "trace.txt.gz")

    def marker(e, text):
        return e.pid == pid and e.name == "tracing_mark_write" and e.detail == text

    begin = one((i for i, e in enumerate(events) if marker(e, "TIMERLAB_ARM_BEGIN")), "arm begin")
    end = one((i for i, e in enumerate(events) if marker(e, "TIMERLAB_ARM_END")), "arm end")
    # An interrupt can rearm the scheduler tick in the same PID context.
    first = one((e for e in events[begin:end] if e.name == "hrtimer_start" and e.pid == pid
                 and attr(e, "function") == "posix_timer_fn"),
                "POSIX hrtimer started inside the marked timer_settime")
    timer = attr(first, "hrtimer")
    symbol = attr(first, "function")
    masked = timer == "(____ptrval____)"
    if not masked and (not re.fullmatch(r"(?:0x)?[0-9a-fA-F]+", timer) or int(timer, 16) == 0):
        raise ValueError(f"unrecognized hrtimer pointer {timer!r}")

    def same_timer(event):
        return attr(event, "function") == symbol and (masked or attr(event, "hrtimer") == timer)
    # Linux 6.8 common_hrtimer_arm adds its base's current time to the relative
    # interval inside timer_settime. Confirm this event is on the probe clock.
    deadline = int(attr(first, "softexpires"))
    if not int(arm["before_ns"]) <= deadline - 10**9 <= int(arm["after_ns"]):
        raise ValueError("initial kernel deadline outside application's timer_settime bracket")
    markers = [i for i, e in enumerate(events) if marker(e, "TIMERLAB_WAKE")]
    if len(markers) != len(wakes):
        raise ValueError(f"{len(wakes)} app observations but {len(markers)} handler markers")
    done = one((i for i, e in enumerate(events) if marker(e, "TIMERLAB_DONE")), "probe completion")
    if not begin < end < markers[0] <= markers[-1] < done:
        raise ValueError("probe markers out of order")
    if masked:
        # Early boot can suppress hashed pointers until enough entropy is
        # available. Reject ambiguous captures rather than treating the mask
        # as an address. The guest runs only one measurement process.
        callbacks = [e for e in events[begin:markers[-1]] if e.name == "hrtimer_expire_entry" and same_timer(e)]
        if len(callbacks) != len(wakes):
            raise ValueError("other POSIX timer callbacks or a missing callback with masked pointers")
    last_expiry = begin
    last_marker = end
    rows = []
    for index, (marker_i, wake) in enumerate(zip(markers, wakes), 1):
        if int(wake["index"]) != index or int(wake["overrun"]) != 0:
            raise ValueError("skipped ordinal or timer signal overrun")
        expiry_i = one((i for i in range(last_marker + 1, marker_i)
                        if events[i].name == "hrtimer_expire_entry" and same_timer(events[i])),
                       f"callback for period {index}")
        expiry = events[expiry_i]
        start = one((e for e in events[last_expiry + 1:expiry_i]
                     if e.name == "hrtimer_start" and e.pid == pid and same_timer(e)),
                    f"arm/rearm for period {index}")
        target = int(attr(start, "softexpires"))
        if (target != deadline + (index - 1) * 10**9 or
                attr(expiry, "function") != attr(first, "function")):
            raise ValueError(f"unexpected deadline or callback for period {index}")
        segment = events[expiry_i + 1:marker_i]
        chain, status = dispatch(segment, expiry, pid)
        app = int(wake["before_ns"])
        trace_mark = events[marker_i]
        if not (expiry.ns <= app + 1000 and app <= int(wake["after_ns"]) <= trace_mark.ns + 1000):
            raise ValueError(f"callback or application timestamps out of order in period {index}")
        times, durations, switch_count = (None,) * 3, (None,) * 4, None
        if chain is not None:
            waking, runnable, switch, switch_count = chain
            # Trace text can round to microseconds, while the app records ns.
            if expiry.ns <= waking.ns <= runnable.ns <= switch.ns <= app + 1000:
                times = waking.ns, runnable.ns, switch.ns
                durations = (waking.ns - expiry.ns, runnable.ns - waking.ns,
                             switch.ns - runnable.ns, app - switch.ns)
            else:
                status = "ambiguous_dispatch_order"
            if (not (path / "upstream-summary.tsv").is_file() and
                    switch.cpu != int(wake["cpu"])):
                raise ValueError(f"pinned process dispatched on unexpected CPU in period {index}")
        if trace_mark.cpu != int(wake["cpu"]) and not (path / "upstream-summary.tsv").is_file():
            raise ValueError(f"pinned probe marker on unexpected CPU in period {index}")
        if status != "complete" and not (path / "upstream-summary.tsv").is_file():
            raise ValueError(f"period {index}: {status}")
        match_method = "callback-deadline-pid" if masked else "pointer-callback"
        rows.append((index, pid, int(wake["cpu"]), timer, match_method, target, int(attr(expiry, "now")),
                     expiry.ns, *times, app, trace_mark.ns, expiry.ns - target, *durations,
                     app - target, switch_count, status))
        last_expiry = expiry_i
        last_marker = marker_i
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    args = parser.parse_args()
    try:
        rows = analyse(args.trial)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{args.trial}: {error}\n")
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows(rows)
