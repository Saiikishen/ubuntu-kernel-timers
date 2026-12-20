"""Inspect intermediate timer activity on the CPU generating each one-shot signal.

Stock guest only. A preceding IRQ and callbacks on that CPU describe temporal
order. This cannot determine which event originally programmed the IRQ or
attribute the same patterns to an untraced kernel.
"""
import argparse
from collections import Counter
import csv
import gzip
from pathlib import Path
import re
import runpy


parser = runpy.run_path(str(Path(__file__).with_name("parse-trace.py")))
attr, one = parser["attr"], parser["one"]
LATENCY = re.compile(r"^(?:# )?(CLOCK_\S+)\s+(ABSTIME|RELTIME) (PERIODIC|ONE-SHOT) max latency:"
                     r"\s+(\d+) ns : \[(OK|FAILED)\]$", re.M)


def write_table(path, data):
    with path.open("w", encoding="utf-8", newline="") as stream:
        fields = list(dict.fromkeys(key for row in data for key in row))
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)


def summarize(items):
    return ",".join(f"{fn}={n}" for fn, n in Counter(items).most_common())


def pm_activity(events, start, shot, pid):
    """Associate PM launches by token. No device name is exposed by these events."""
    ts, cpu = shot["syscall_ns"], shot["signal_cpu"]
    base = dict(shot=shot["shot"], clock=shot["clock"], mode=shot["mode"],
                signal_cpu=cpu, syscall_ns=ts, probe_pid=pid)
    output = []
    for i in range(start, len(events)):
        expiry = events[i]
        if expiry.ns >= shot["final_irq_ns"]:
            break
        if (expiry.name != "hrtimer_expire_entry" or
                attr(expiry, "function") != "pm_suspend_timer_fn"):
            continue
        token = attr(expiry, "hrtimer")
        row = dict(base, timer_token=token, expiry_cpu=expiry.cpu, expiry_ns=expiry.ns,
                   expiry_since_syscall_ns=expiry.ns-ts)
        output.append(row)
        if not re.fullmatch(r"[\da-fA-F]+", token) or not int(token, 16):
            continue
        arm = next((e for e in reversed(events[:i])
                    if e.name in ("hrtimer_start", "hrtimer_expire_entry")
                    and attr(e, "hrtimer") == token), None)
        if not arm or arm.name != "hrtimer_start" or attr(arm, "function") != "pm_suspend_timer_fn":
            continue
        soft, hard = int(attr(arm, "softexpires")), int(attr(arm, "expires"))
        row.update(arm_ns=arm.ns, arm_pid=arm.pid, arm_cpu=arm.cpu,
                   arm_since_syscall_ns=arm.ns-ts, soft_since_syscall_ns=soft-ts,
                   hard_since_syscall_ns=hard-ts, slack_ns=hard-soft)
        # Match the PM work item queued inside this callback's IRQ to
        # its last queue event in the preceding 100 ms before the arm.
        for e in events[i+1:]:
            if e.cpu != expiry.cpu:
                continue
            if e.name in ("local_timer_exit", "hrtimer_expire_entry"):
                break
            if e.name != "workqueue_queue_work" or attr(e, "function") != "pm_runtime_work":
                continue
            work = attr(e, "struct")
            if not re.fullmatch(r"[\da-fA-F]+", work) or not int(work, 16):
                break
            row.update(work_token=work, requeue_ns=e.ns)
            for prior in reversed(events[:i]):
                if prior.ns < arm.ns - 100_000_000:
                    break
                if (prior.ns <= arm.ns and prior.name == "workqueue_queue_work"
                        and attr(prior, "function") == "pm_runtime_work" and attr(prior, "struct") == work):
                    row.update(queue_ns=prior.ns, queue_pid=prior.pid, queue_cpu=prior.cpu,
                               queue_since_syscall_ns=prior.ns-ts)
                    break
            break
    local = sum(row['expiry_cpu'] == cpu for row in output)
    return [dict(row, prior_pm_count=local, other_cpu_pm_count=len(output)-local)
            for row in (output or [base])]


def measure(number, case, window, pid, details):
    clock, mode, _, latency, result = case
    sig = one((i for i, event in enumerate(window) if event.name == "signal_generate"
               and attr(event, "pid") == str(pid) and attr(event, "sig") == "64"), "SIGRTMAX")
    signal = window[sig]
    callback = "alarmtimer_fired" if clock.endswith("_ALARM") else "posix_timer_fn"
    arm = one((i for i, e in enumerate(window[:sig]) if e.name == "hrtimer_start" and e.pid == pid
               and attr(e, "function") == callback), "initial timer arm")
    local = [e for e in window[arm + 1:sig] if e.cpu == signal.cpu]
    irq = [i for i, e in enumerate(local) if e.name == "local_timer_entry"]
    if not irq or any(e.name == "local_timer_exit" for e in local[irq[-1]:]):
        raise ValueError(f"no enclosing local timer interrupt for shot {number}")
    expiry = one((e for e in local[irq[-1]:] if e.name == "hrtimer_expire_entry"
                  and attr(e, "function") == callback), "final timer callback")
    if attr(expiry, "hrtimer") != attr(window[arm], "hrtimer"):
        raise ValueError(f"timer identity changed in shot {number}")

    # Timer wheel callbacks can run in a softirq after local_timer_exit.
    # Keep their order, without assigning them to a particular hardware IRQ.
    high, wheel, queued = [], [], []
    work_timer = False
    for i, event in enumerate(local):
        name = event.name
        fn = ""
        if name == "timer_expire_exit":
            work_timer = False
            continue
        if name in ("hrtimer_expire_entry", "timer_expire_entry", "workqueue_queue_work"):
            fn = attr(event, "function")
            if name == "timer_expire_entry":
                work_timer = fn == "delayed_work_timer_fn"
            if i < irq[-1]:
                if name == "hrtimer_expire_entry":
                    high.append(fn)
                elif name == "timer_expire_entry":
                    wheel.append(fn)
                elif work_timer:
                    queued.append(fn)
        elif name not in ("local_timer_entry", "local_timer_exit"):
            continue
        details.append(dict(shot=number, cpu=event.cpu, ns=event.ns,
                            since_syscall_ns=event.ns - window[0].ns,
                            phase="before" if i < irq[-1] else "final_irq", event=name, function=fn))
    prior = local[irq[-2]].ns if len(irq) > 1 else None
    return dict(shot=number, clock=clock, mode=mode, latency_ns=int(latency), verdict=result,
                syscall_ns=window[0].ns, arm_cpu=window[arm].cpu, signal_cpu=signal.cpu,
                arm_ns=window[arm].ns, prior_irq_count=len(irq)-1, last_prior_irq_ns=prior,
                final_irq_ns=local[irq[-1]].ns, callback_ns=expiry.ns, signal_ns=signal.ns,
                prior_hrtimers=summarize(high), prior_timers=summarize(wheel),
                prior_work_queued_in_delayed_timer=summarize(queued))


def analyze(path, *, native=False):
    def text(name):
        return (path / name).read_text(encoding="utf-8").strip()
    if text("runner-exit.txt") != "0" or "[mono]" not in text("trace-clock.txt"):
        raise ValueError("incomplete guest capture or incorrect trace clock")
    if text("clocksource.txt") != text("clocksource-after.txt"):
        raise ValueError("guest clocksource changed")
    blocks = re.split(r"^per_cpu/cpu\d+/stats$", text("trace-stats.txt"), flags=re.M)[1:]
    if not blocks:
        raise ValueError("missing guest ftrace statistics")
    for block in blocks:
        for key in ("overrun", "commit overrun", "dropped events"):
            if re.findall(rf"^{key}:\s*(\d+)$", block, re.M) != ["0"]:
                raise ValueError(f"missing or nonzero guest trace counter: {key}")
    tap = text("timers.tap")
    # The native caller validates its own TAP with the kselftest '# ' prefix.
    if not native:
        tools = runpy.run_path(str(Path(__file__).with_name("analyze-oneshot.py")))
        tools["require"](tools["props"](path / "host-manifest.txt")["variant"] == "baseline",
                         "expected a stock activity capture")
        tools["require"](text("test-exit.txt") == ("1" if "[FAILED]" in tap else "0"),
                         "incorrect activity selftest exit")
        tools["read_shots"](tap)
    cases = LATENCY.findall(tap)
    events = parser["read_events"](path / "trace.txt.gz")
    pid = one({int(attr(e, "pid")) for e in events if e.name == "signal_generate"
               and attr(e, "sig") == "64" and attr(e, "comm") in ("oneshot-traced", "set-timer-lat")}, "target PID")
    starts = [i for i, e in enumerate(events) if e.pid == pid and e.name == "sys_enter"]
    if len(starts) != len(cases) or len(starts) not in (12, 24):
        raise ValueError(f"got {len(starts)} timer_settime calls and {len(cases)} results")
    shots, details, pm = [], [], []
    for case, start, end in zip(cases, starts, starts[1:] + [len(events)]):
        if case[2] == "ONE-SHOT":
            shots.append(measure(len(shots) + 1, case, events[start:end], pid, details))
            pm.extend(pm_activity(events, start, shots[-1], pid))
    if len(shots) != 12 or len({(s["clock"], s["mode"]) for s in shots}) != 12:
        raise ValueError("incomplete or duplicated one-shot cases")
    # Preserve the queueing task's name without changing the generic event parser.
    names = {}
    with gzip.open(path / "trace.txt.gz", "rt") as trace:
        for line in trace:
            if "workqueue_queue_work" in line and (m := parser["LINE"].match(line)):
                key = (int(m[1]), int(m[2]), int(m[3])*10**9 + int(m[4].ljust(9, "0")))
                names[key] = line[:m.start(1)-1].strip()
    for row in pm:
        if "queue_ns" in row:
            row["queue_comm"] = names[row["queue_pid"], row["queue_cpu"], row["queue_ns"]]
    write_table(path / "oneshot-activity.tsv", shots)
    write_table(path / "oneshot-events.tsv", details)
    write_table(path / "oneshot-pm.tsv", pm)
    print(f"{len(shots)} one-shot signals, {sum(s['prior_irq_count'] for s in shots)} prior local timer IRQs")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("trial", type=Path)
    analyze(cli.parse_args().trial)
