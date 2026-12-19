"""Join each guest POSIX timer callback to the corresponding host vCPU history."""

import argparse
import bisect
import csv
from pathlib import Path
import re
import runpy
from statistics import median

from analyze import SECOND, require, tsv


HERE = Path(__file__).resolve().parent
GUEST = runpy.run_path(str(HERE / "parse-trace.py"))
SHARED = runpy.run_path(str(HERE / "shared-report.py"))


def number(detail, key):
    found = re.search(r"(?:^|\s)" + re.escape(key) + r"=(\d+)\b", detail)
    return int(found[1]) if found else None


def irq_at(events, expiry):
    """Only credit a completed matching interrupt frame enclosing this callback."""
    stack = []
    enclosed = None
    for event in events:
        if event.cpu != expiry.cpu:
            continue
        if event.name in {"local_timer_entry", "irq_handler_entry"}:
            stack.append(event)
        elif event is expiry and stack:
            enclosed = stack[-1]
        elif event.name in {"local_timer_exit", "irq_handler_exit"}:
            name = event.name.replace("exit", "entry")
            if not stack or stack[-1].name != name:
                stack.clear()
                continue
            entry = stack.pop()
            if entry is enclosed and (number(entry.detail, "irq") == number(event.detail, "irq")
                                      and number(entry.detail, "vector") == number(event.detail, "vector")):
                return entry, event
    return None, None


def scheduler_segments(events, tid):
    """Durations between adjacent, consistent transition observations for this TID."""
    previous = None
    segments = []
    last_exit_hlt = False
    for event in events:
        if event.pid == tid:
            if event.name == "kvm_entry":
                last_exit_hlt = False
            elif event.name == "kvm_exit":
                last_exit_hlt = bool(re.search(r"\breason hlt\b", event.detail, re.I))
        if event.name == "sched_switch" and number(event.detail, "prev_pid") == tid:
            state = re.search(r"\bprev_state=(\S+)", event.detail)
            require(state is not None, "missing outgoing task state")
            before, after = "on_cpu", "runnable" if state[1].startswith("R") else "blocked"
        elif event.name == "sched_switch" and number(event.detail, "next_pid") == tid:
            before, after = "runnable", "on_cpu"
        elif event.name == "sched_wakeup" and number(event.detail, "pid") == tid:
            before, after = "blocked", "runnable"
        else:
            continue
        if previous is not None:
            when, state, after_hlt = previous
            if event.ns > when and state == before:
                segments.append((when, event.ns, state, after_hlt))
        previous = event.ns, after, after == "blocked" and last_exit_hlt
    return segments


def schedule_overlap(segments, low, high):
    totals = dict(on_cpu=0, blocked=0, runnable=0)
    after_hlt_ns = 0
    for start, end, state, after_hlt in segments:
        if start >= high:
            break
        duration = max(0, min(end, high) - max(start, low))
        totals[state] += duration
        if after_hlt:
            after_hlt_ns += duration
    return {**totals, "unresolved": high - low - sum(totals.values()),
            "blocked_after_hlt": after_hlt_ns}


def apic_event(event, tid, cpu, vector):
    if event.name == "kvm_inj_virq" and event.pid == tid and vector is not None:
        match = re.match(r"IRQ (0x[0-9a-fA-F]+)\b", event.detail)
        if match and int(match[1], 16) == vector:
            return "inject"
    if event.name in ("kvm_apic_accept_irq", "kvm_apicv_accept_irq") and vector is not None:
        match = re.search(r"\bapicid (?:0x)?([0-9a-fA-F]+) vec (\d+)", event.detail)
        if match and (int(match[1], 16), int(match[2])) == (cpu, vector):
            return "accept_attempt"
    return None


def irq_candidates(events, tid, cpu, vector, low, high, row):
    """Counts and timestamps include potentially unrelated ticks of the same vector."""
    for label in ("inject", "accept_attempt"):
        selected = [e for e in events if low <= e.ns <= high and apic_event(e, tid, cpu, vector) == label]
        row[f"host_{label}_candidate_count"] = len(selected) if vector is not None else None
        row[f"host_{label}_last_candidate_raw_ns"] = selected[-1].ns if selected else None
    hlt = [e for e in events if low <= e.ns <= high and e.name == "kvm_exit"
           and e.pid == tid and re.search(r"\breason hlt\b", e.detail, re.I)]
    row["host_hlt_exits_in_search_window"] = len(hlt)


def host_timer_candidates(lapic, tid, low, high, row):
    """Describe matched host timer firings inside this window. Guest POSIX IDs are unrelated."""
    firings = [t for t in lapic or () if int(t["tid"]) == tid and low <= int(t["expire_raw_ns"]) <= high]
    last = max(firings, key=lambda t: int(t["expire_raw_ns"])) if firings else {}
    row["host_lapic_candidate_count"] = len(firings) if lapic is not None else None
    for key in ("start_raw_ns", "programmed_raw_estimate_ns", "expire_raw_ns", "base_late_ns", "tmict_count",
                "guest_interval_from_count_ns", "host_programmed_mono_interval_ns",
                "host_programmed_raw_interval_ns", "raw_minus_mono_programmed_interval_ns",
                "callback_late_estimate_ns", "clock_sample_span_ns", "sampled_raw_minus_mono_spread_ns"):
        row[f"host_lapic_last_candidate_{key}"] = last.get(key)
    due = last.get("programmed_raw_estimate_ns")
    row["last_lapic_due_minus_guest_deadline_low_ns"] = int(due) - row["host_deadline_high_raw_ns"] if due else None
    row["last_lapic_due_minus_guest_deadline_high_ns"] = int(due) - row["host_deadline_low_raw_ns"] if due else None
    observed_raw = int(last["expire_raw_ns"]) - int(last["start_raw_ns"]) if last else None
    row["host_lapic_observed_program_to_fire_raw_ns"] = observed_raw
    requested = last.get("guest_interval_from_count_ns")
    row["host_observed_raw_minus_count_interval_ns"] = observed_raw - int(requested) if requested else None
    return last


def host_wake_chain(events, row, timer):
    """Find consecutive host observations by target TID and the guest's IRQ vector."""
    fields = ("host_expiry_to_vcpu_runnable_ns", "host_vcpu_runnable_to_switch_ns",
              "host_vcpu_switch_to_inject_ns")
    row.update(dict.fromkeys(fields))
    if row["host_lapic_candidate_count"] != 1 or not timer:
        return "no_unique_timer_firing"
    tid = row["host_vcpu_tid"]
    start = int(timer["expire_raw_ns"])
    segment = [e for e in events if e.ns >= start]
    injections = [e for e in segment if apic_event(e, tid, row["guest_callback_cpu"],
                                                    row["guest_irq_vector"]) == "inject"]
    if len(injections) != 1:
        return "no_unique_injection_after_firing"
    end = segment.index(injections[0])
    wakes = [e for e in segment[:end] if e.name == "sched_wakeup" and number(e.detail, "pid") == tid]
    dispatches = [e for e in segment[:end] if e.name == "sched_switch" and number(e.detail, "next_pid") == tid]
    if len(wakes) != 1 or len(dispatches) != 1 or wakes[0].ns > dispatches[0].ns:
        return "no_unique_wake_and_dispatch"
    row.update(zip(fields, (wakes[0].ns - start, dispatches[0].ns - wakes[0].ns,
                            injections[0].ns - dispatches[0].ns)))
    return "ordered_vcpu_and_vector_match"


def programmed_request(events, irq, expiry, stage, timer, offset_low, offset_high, row):
    """Pair a same-CPU source request, LAPIC write, and uniquely observed host timer."""
    fields = ("guest_requested_expiry_ns", "guest_clockevent_request_ns", "guest_lapic_program_ns",
              "guest_tmict_count", "request_minus_posix_deadline_ns", "guest_requested_interval_ns",
              "host_arm_minus_mapped_guest_program_low_ns", "host_arm_minus_mapped_guest_program_high_ns")
    row.update(dict.fromkeys(fields))
    overlap = [e for e in events if e.cpu == expiry.cpu and e.ns < (irq.ns if irq else expiry.ns)
               and e.name in {"clockevent_request", "lapic_program"}]
    writes = [k for k, e in enumerate(overlap) if e.name == "lapic_program"]
    if not writes:
        return "guest_programming_unavailable"
    if row["host_lapic_candidate_count"] != 1 or not timer.get("tmict_count"):
        return "no_unique_host_timer_count"
    # The guest can reprogram its clock-event device ahead of expiry. A count
    # that matched an earlier superseded write is not evidence for this IRQ.
    last = overlap[writes[-1]]
    count = number(last.detail, "ticks")
    row["guest_lapic_program_ns"] = last.ns
    row["guest_tmict_count"] = count
    if count != int(timer["tmict_count"]):
        return "latest_guest_and_host_counts_differ"
    arm_ns = int(timer["start_raw_ns"])
    row["host_arm_minus_mapped_guest_program_low_ns"] = arm_ns - (last.ns + offset_high)
    row["host_arm_minus_mapped_guest_program_high_ns"] = arm_ns - (last.ns + offset_low)
    # The TMICT write executes after the guest function probe. Retain only
    # matches that also align within 2 ms under the measured kvm-clock rate.
    if (row["host_arm_minus_mapped_guest_program_low_ns"] > 2_000_000 or
            row["host_arm_minus_mapped_guest_program_high_ns"] < -2_000_000):
        return "count_match_timestamps_disagree"
    begin = writes[-2] + 1 if len(writes) >= 2 else 0
    requests = [e for e in overlap[begin:writes[-1]] if e.name == "clockevent_request"]
    if not requests or requests[-1].pid != last.pid:
        return "no_preceding_source_request"
    req = requests[-1]
    target = number(req.detail, "expires")
    if target is None or target < req.ns or req.ns > last.ns:
        return "invalid_source_request"
    # The request probe and LAPIC function run synchronously. The nearest
    # request on this CPU must be adjacent in programming activity and time.
    if last.ns - req.ns > 500_000:
        return "source_request_not_adjacent"
    row["guest_clockevent_request_ns"] = req.ns
    row["guest_requested_expiry_ns"] = target
    row["guest_requested_interval_ns"] = target - req.ns
    row["request_minus_posix_deadline_ns"] = target - stage["deadline_ns"]
    return "paired"


def validate_host(path):
    require("[mono_raw]" in (path / "host-clock.txt").read_text(), "host requires mono_raw")
    stats = (path / "host-trace-stats.txt").read_text()
    losses = re.findall(r"^\s*(?:overrun|commit overrun|dropped events):\s*(\d+)", stats, re.M)
    require(losses and not any(map(int, losses)), "host trace loss or missing stats")
    cpus = tsv(path / "host-vcpus.tsv")
    mapping = {int(r["vcpu"]): int(r["tid"]) for r in cpus}
    require(len(mapping) == len(set(mapping.values())) == len(cpus), "ambiguous host vCPU TIDs")
    return mapping


def analyze_trial(path):
    cpus = validate_host(path)
    stages = [dict(zip(GUEST["FIELDS"], values)) for values in GUEST["analyse"](path)]
    require((path / "clocksource.txt").read_text().strip() == "kvm-clock", "requires kvm-clock")
    count = len(stages)
    guest_events = GUEST["read_events"](path / "trace.txt.gz")
    host = GUEST["read_events"](path / "host-trace.txt.gz")
    require(host and all(a.ns <= b.ns for a, b in zip(host, host[1:])), "host trace missing/out of order")
    transitions = SHARED["transitions"](tsv(path / "shared.tsv"), count)
    kernel_marks = tsv(path / "qemu-raw.tsv")
    readings = tsv(path / "probe.tsv")
    pre = [r for r in readings if r["kind"] == "ping-pre"]
    post = [r for r in readings if r["kind"] == "ping-post"]
    expected = "P" * len(pre) + "AB" + "W" * count + "P" * len(post) + "D"
    require("".join(r["marker"] for r in kernel_marks) == expected and len(pre) == len(post) == 16,
            "guest/host marker count/order mismatch")
    port_marks = []
    for e in host:
        if e.name == "kvm_pio" and e.pid in cpus.values():
            mark = re.search(r"pio_write at 0xe9 size 1 count 1 val 0x([0-9a-fA-F]+)", e.detail)
            if mark:
                port_marks.append((e, chr(int(mark[1], 16) & 255)))
    sequence = "".join(mark for _, mark in port_marks)
    require(sequence.count(expected) == 1, "no unique complete KVM vCPU marker stream in host trace")
    start = sequence.index(expected)
    pio = [e for e, _ in port_marks[start:start + len(expected)]]
    require(host[0].ns < pio[0].ns and host[-1].ns > pio[-1].ns, "trace extent does not cover marker stream")
    require(all(any(e.name == "kvm_entry" and e.pid == t for e in host) for t in cpus.values()),
            "missing KVM entry for a mapped vCPU")
    pings = [r for r in kernel_marks if r["marker"] == "P"]
    rates = [1000 * (int(g1["before_ns"]) - int(g0["before_ns"])) /
             (int(h1["before_ns"]) - int(h0["before_ns"]))
             for g0, g1, h0, h1 in zip(pre, post, pings[:16], pings[16:])]
    arm_a, arm_b = kernel_marks[len(pre):len(pre) + 2]
    arm_low = max(transitions["A", 0][0], int(arm_a["before_ns"]))
    arm_high = min(transitions["B", 0][1], int(arm_b["after_ns"]))
    require(arm_low <= arm_high, "disjoint arm intervals")
    guest_wakes = [r for r in readings if r["kind"] == "wake"]
    host_wakes = [r for r in kernel_marks if r["marker"] == "W"]
    require(len(guest_wakes) == count == len(host_wakes), "incomplete wake sequence")
    scheduler = {tid: scheduler_segments(host, tid) for tid in cpus.values()}
    host_times = [e.ns for e in host]
    lapic_path = path / "host-lapic.tsv"
    lapic = tsv(lapic_path) if lapic_path.is_file() else None
    rows = []
    for s, gw, hw in zip(stages, guest_wakes, host_wakes):
        i = s["index"]
        require(int(gw["index"]) == i, "guest W ordinal differs")
        expiry = GUEST["one"]((e for e in guest_events if e.ns == s["expire_ns"] and
                              e.name == "hrtimer_expire_entry" and "function=posix_timer_fn" in e.detail),
                             f"guest callback {i}")
        cpu = expiry.cpu
        tid = cpus[cpu]
        irq, irq_end = irq_at(guest_events, expiry)
        vector = number(irq.detail, "vector") if irq else None
        # The synchronous guest port write encloses both the host KVM PIO event
        # and the QEMU logfile write. Intersect their offset bounds at this wake.
        # Guest and host clocks are assumed to advance equally only during the
        # short interval from IRQ/callback to W. The reported calibration checks
        # the average clock rate across a run, not its instantaneous rate.
        kvm_w = pio[len(pre) + 1 + i]
        offset_low = int(hw["before_ns"]) - int(gw["after_ns"])
        offset_high = min(int(hw["after_ns"]), kvm_w.ns + 1000) - int(gw["before_ns"])
        require(offset_low <= offset_high, f"disjoint W clock anchors at signal {i}")
        cb_low, cb_high = expiry.ns + offset_low - 1000, expiry.ns + offset_high + 1000
        deadline_low, deadline_high = arm_low + i * SECOND, arm_high + i * SECOND
        first_store, last_store = transitions["W", i]
        late_low, late_high = first_store - deadline_high, last_store - deadline_low
        row = dict(index=i, guest_callback_cpu=cpu, guest_interrupted_pid=expiry.pid, host_vcpu_tid=tid,
                   kvm_handler_port_raw_ns=kvm_w.ns,
                   guest_deadline_to_callback_ns=s["deadline_to_expire_ns"],
                   guest_callback_to_app_ns=s["app_ns"] - expiry.ns,
                   guest_irq=irq.name if irq else None, guest_irq_detail=irq.detail if irq else None,
                   guest_irq_vector=vector, guest_irq_entry_ns=irq.ns if irq else None,
                   guest_irq_exit_ns=irq_end.ns if irq_end else None,
                   guest_irq_entry_to_callback_ns=expiry.ns - irq.ns if irq else None,
                   host_deadline_low_raw_ns=deadline_low, host_deadline_high_raw_ns=deadline_high,
                   estimated_callback_low_raw_ns=cb_low, estimated_callback_high_raw_ns=cb_high,
                   estimated_irq_entry_low_raw_ns=irq.ns + offset_low - 1000 if irq else None,
                   estimated_irq_entry_high_raw_ns=irq.ns + offset_high + 1000 if irq else None,
                   host_store_late_low_ns=late_low, host_store_late_high_ns=late_high,
                   host_store_class=SHARED["classification"](late_low, late_high),
                   guest_ms_per_host_second=round(median(rates), 4))
        # Restrict the measured lateness window to the common interior, and
        # intersect with the actual trace extent before computing state coverage.
        end = max(deadline_high, cb_low)
        low, high = max(deadline_high, host[0].ns), min(end, host[-1].ns)
        coverage = schedule_overlap(scheduler[tid], low, max(low, high))
        coverage["unresolved"] += (end - deadline_high) - max(0, high - low)
        row["host_late_window_ns"] = end - deadline_high
        for state, total in coverage.items():
            row[f"vcpu_{state}_ns"] = total
        # Look at same-vector events from the deadline to the mapped IRQ,
        # allowing for the mapped uncertainty. This never asserts target identity.
        search_high = row["estimated_irq_entry_high_raw_ns"] if irq else cb_high
        left = bisect.bisect_left(host_times, deadline_low)
        right = bisect.bisect_right(host_times, search_high)
        irq_candidates(host[left:right], tid, cpu, vector, deadline_low, search_high, row)
        timer = host_timer_candidates(lapic, tid, deadline_low, search_high, row)
        row["host_wake_chain"] = host_wake_chain(host[left:right], row, timer)
        row["guest_programming_match"] = programmed_request(guest_events, irq, expiry, s, timer,
                                                            offset_low, offset_high, row)
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        rows = analyze_trial(args.trial)
    except (OSError, ValueError, KeyError, IndexError) as error:
        parser.exit(1, f"{args.trial}: {error}\n")
    dest = args.output or args.trial / "delivery-wakes.tsv"
    with dest.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0], delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
