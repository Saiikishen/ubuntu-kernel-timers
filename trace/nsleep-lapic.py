"""Connect a sleeping test task's guest interrupt to the host LAPIC countdown."""

import argparse
from bisect import bisect_left, bisect_right
from collections import defaultdict
import csv
from pathlib import Path
import re
import runpy

from analyze import tsv


HERE = Path(__file__).resolve().parent
read_events = runpy.run_path(str(HERE / "parse-trace.py"))["read_events"]
lapic = runpy.run_path(str(HERE / "lapic-timers.py"))


def field(event, key):
    match = re.search(r"(?:^|\s)" + key + r"=(\S+)", event.detail)
    return match[1] if match else None


def guest_wake_chains(events, pid):
    requests, programs = {}, {}
    frames = defaultdict(list)
    wakes = []
    for event in events:
        cpu = event.cpu
        stack = frames[cpu]
        if event.name == "clockevent_request":
            requests[cpu] = event
        elif event.name == "lapic_program":
            req = requests.pop(cpu, None)
            programs[cpu] = req, event
        elif event.name == "local_timer_entry":
            req, prog = programs.get(cpu, (None, None))
            stack.append({"irq": event, "req": req, "prog": prog, "expiry": None, "wakes": []})
        elif event.name == "hrtimer_expire_entry" and stack:
            stack[-1]["expiry"] = event
        elif event.name == "sched_waking" and field(event, "pid") == str(pid):
            if stack:
                frame = stack[-1]
                frame["wakes"].append((event, frame["expiry"]))
            else:
                wakes.append((event, None, None, None, None))
        elif event.name == "local_timer_exit" and stack:
            frame = stack.pop()
            if field(event, "vector") != field(frame["irq"], "vector"):
                raise ValueError("mismatched guest local timer entry and exit")
            wakes.extend((w, frame["irq"], cb, frame["req"], frame["prog"])
                         for w, cb in frame["wakes"])
    return sorted(wakes, key=lambda w: w[0].ns)


def pair(sample, begin, end, wakes, times, timers, injections):
    clock = int(sample["clock_id"])
    target = int(sample["length_ns"])
    guest_elapsed = int(sample["clock_end_ns"]) - int(sample["clock_start_ns"])
    row = dict(seq=int(sample["seq"]), clock_id=clock, mode=sample["mode"], iteration=sample["iteration"],
               length_ns=target, guest_elapsed_ns=guest_elapsed, guest_late_ns=guest_elapsed - target,
               host_pio_late_low_ns=int(end["before_ns"]) - int(begin["after_ns"]) - target,
               host_pio_late_high_ns=int(end["after_ns"]) - int(begin["before_ns"]) - target)
    start = int(sample["mono_after_s_ns"])
    stop = int(sample["mono_before_e_ns"])
    candidates = wakes[bisect_left(times, start - 1000):bisect_right(times, stop + 1000)]
    if len(candidates) != 1:
        return row, f"target_wakes_{len(candidates)}"
    wake, irq, callback, request, prog = candidates[0]
    if not all((irq, callback, request, prog)):
        return row, "missing_guest_timer_chain"
    func = field(callback, "function")
    if func not in ("hrtimer_wakeup", "alarmtimer_fired"):
        return row, "other_callback_" + str(func)
    row.update(cpu=irq.cpu, wake_callback=func, guest_irq_to_waking_ns=wake.ns - irq.ns)
    if request.pid != prog.pid or not 0 <= prog.ns - request.ns <= 500_000:
        return row, "ambiguous_guest_request"
    count = int(field(prog, "ticks"), 0)
    due = int(field(request, "expires"), 0)
    row.update(guest_ticks=count, guest_program_ns=prog.ns, guest_clockevent_due_ns=due,
               guest_last_request_ns=due - request.ns,
               guest_event_minus_est_sleep_due_ns=due - (start + target))
    # S and E synchronously bracket port writes. Only use this time mapping for
    # kvm-clock. Count, vCPU, time proximity and interrupt vector must all agree.
    raw_s = (int(begin["before_ns"]) + int(begin["after_ns"])) // 2
    raw_e = (int(end["before_ns"]) + int(end["after_ns"])) // 2
    guest_s = (int(sample["mono_before_s_ns"]) + start) // 2
    guest_e = (int(sample["mono_after_e_ns"]) + stop) // 2
    def raw(t):
        return raw_s + (t - guest_s) * (raw_e - raw_s) // (guest_e - guest_s)
    matched = [h for h in timers.get((irq.cpu, count), ())
               if abs(int(h["start_raw_ns"]) - raw(prog.ns)) <= 2_000_000
               and abs(int(h["expire_raw_ns"]) - raw(irq.ns)) <= 2_000_000]
    if len(matched) != 1:
        return row, f"host_timer_matches_{len(matched)}"
    h = matched[0]
    fire = int(h["expire_raw_ns"])
    inject = injections.get((int(h["tid"]), int(field(irq, "vector"), 0)), [])
    # E is emitted after the target wakes. The synchronous QEMU write falls
    # between the guest's before/after-E reads. Map the IRQ with that local
    # offset bracket rather than accepting a subsequent tick of the same vector.
    irq_high = irq.ns + int(end["after_ns"]) - int(sample["mono_before_e_ns"]) + 2000
    lo = bisect_left(inject, fire)
    hi = bisect_right(inject, min(irq_high, int(end["after_ns"]), fire + 2_000_000))
    duration = fire - int(h["start_raw_ns"])
    excess = duration - (due - request.ns)
    row.update(host_program_raw_ns=h["start_raw_ns"], host_fire_raw_ns=fire,
               host_arm_to_fire_raw_ns=duration, countdown_excess_ns=excess,
               residual_after_countdown_ns=row["guest_late_ns"] - excess,
               host_programmed_mono_ns=h["host_programmed_mono_interval_ns"],
               nominal_interval_from_count_ns=h["guest_interval_from_count_ns"],
               host_mono_base_late_ns=h["base_late_ns"])
    if hi - lo != 1:
        return row, f"timer_matched_injection_candidates_{hi-lo}"
    row["host_fire_to_inject_ns"] = inject[lo] - fire
    return row, "matched"


def analyze(trial):
    if any((trial / name).read_text().strip() != "kvm-clock"
           for name in ("clocksource.txt", "clocksource-after.txt")):
        raise ValueError("requires a verified kvm-clock guest")
    losses = re.findall(r"^(?:overrun|commit overrun|dropped events):\s*(\d+)",
                        (trial / "trace-stats.txt").read_text(), re.M)
    if not losses or any(map(int, losses)):
        raise ValueError("guest ftrace loss or missing statistics")
    wakes = guest_wake_chains(read_events(trial / "trace.txt.gz"), int((trial / "probe-pid.txt").read_text()))
    times = [w[0].ns for w in wakes]
    timers = defaultdict(list)
    for h in tsv(trial / "host-lapic.tsv"):
        if h["tmict_count"]:
            timers[int(h["vcpu"]), int(h["tmict_count"])].append(h)
    injections = defaultdict(list)
    for event in lapic["events"](trial / "host-trace.txt.gz"):
        if event.name == "kvm_inj_virq":
            match = re.match(r"IRQ (0x[0-9a-fA-F]+)\b", event.detail)
            if match:
                injections[event.tid, int(match[1], 16)].append(event.ns)
    samples = tsv(trial / "nsleep-samples.tsv")
    marks = tsv(trial / "qemu-raw.tsv")
    if "".join(m["marker"] for m in marks) != "P" + "SE" * len(samples) + "D":
        raise ValueError("guest and host source markers differ")
    rows = []
    for i, sample in enumerate(samples):
        if int(sample["seq"]) != i + 1:
            raise ValueError("missing sample")
        if int(sample["length_ns"]) != 1_000_000_000 or sample["mode"] == "warmup" or int(sample["rc"]):
            continue
        row, status = pair(sample, marks[1+2*i], marks[2+2*i], wakes, times, timers, injections)
        row["join_status"] = status
        rows.append(row)
    if not rows:
        raise ValueError("no one-second sleep measurements")
    names = list(dict.fromkeys(key for row in rows for key in row))
    with (trial / "nsleep-lapic.tsv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, names, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{sum(row['join_status']=='matched' for row in rows)} of {len(rows)} one-second sleeps matched")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    analyze(parser.parse_args().trial)
