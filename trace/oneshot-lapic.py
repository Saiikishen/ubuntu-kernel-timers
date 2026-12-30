"""Bound the contribution from WSL's last software LAPIC countdown.

Host-only association. A unique nearby IRQ 0xec and arm are necessary for a
candidate, but they cannot prove which guest callback delivered the signal.
"""
import argparse
import csv
from pathlib import Path
import re
import runpy
from statistics import median

from analyze import BOUND, SECOND, field, require, tsv
import oneshot_markers

HERE = Path(__file__).resolve().parent
lapic = runpy.run_path(str(HERE / "lapic-timers.py"))
clocks = runpy.run_path(str(HERE / "analyze-nsleep-clocks.py"))

# x86 LOCAL_TIMER_VECTOR in the paired Ubuntu source. Include reinjections
# when checking uniqueness. Never treat a reinjection as an independent arm.
IRQ = re.compile(r"IRQ 0xec\b")
PORT = re.compile(r"pio_write at 0x(?:2f8|e9) size 1 count 1 val (0x[0-9a-f]+)")
MSR = re.compile(r"msr_write (6e0|838) = (0x[0-9a-f]+)")
SHOT = re.compile(r"^(CLOCK_\S+)\s+(ABSTIME|RELTIME) ONE-SHOT max latency:\s+(\d+) ns : \[(OK|FAILED)\]$", re.M)
LIMIT = 2_000_000  # 2 ms association window in host CLOCK_MONOTONIC_RAW
HZ = 100          # Linux USER_HZ on the x86-64 WSL host, not guest CONFIG_HZ


def trace_data(trial, symbols):
    require("[mono_raw]" in field(trial, "host-clock.txt"), "expected mono_raw tracing")
    stats = field(trial, "host-trace-stats.txt")
    blocks = re.split(r"^per_cpu/cpu\d+/stats$", stats, flags=re.M)[1:]
    require(blocks, "missing per-CPU trace statistics")
    for block in blocks:
        for key in ("overrun", "commit overrun", "dropped events"):
            require(re.findall(rf"^{key}:\s*(\d+)$", block, re.M) == ["0"],
                    f"missing or nonzero host trace counter: {key}")
    cpus = {int(r["tid"]): int(r["vcpu"]) for r in tsv(trial / "host-vcpus.tsv")}
    require(len(cpus) == 2 and set(cpus.values()) == {0, 1}, "invalid host vCPU mapping")
    boundary, port, irqs, timers = [], [], [], []
    previous, active, owners = {}, {}, {}
    for e in lapic["events"](trial / "host-trace.txt.gz"):
        if e.name == "tracing_mark_write":
            boundary.append(e.detail)
        if e.name == "hrtimer_expire_entry":
            token, callback = lapic["token_and_function"](e)
            armed = active.pop(token, None)
            if armed and armed.get("msr"):
                require(armed["function"] == callback, "KVM timer callback changed")
                now = int(re.search(r"\bnow=(\d+)", e.detail)[1])
                require(now >= armed["deadline"], "KVM timer callback before deadline")
                timers.append(dict(armed, fire=e.ns, base_late=now-armed["deadline"]))
            continue
        if e.tid not in cpus:
            continue
        if e.name == "kvm_pio" and (m := PORT.fullmatch(e.detail)):
            if (byte := chr(int(m[1], 16))) in "PSseED":
                port.append((byte, e))
        if e.name == "kvm_inj_virq" and IRQ.match(e.detail):
            irqs.append(e)
        # For TSC-deadline KVM handles the register write before logging
        # kvm_msr. Require the per-vCPU sequence hrtimer_start -> software
        # timer state -> deadline/TMICT write, on the same vCPU, every time.
        if e.name == "hrtimer_start":
            token, callback = lapic["token_and_function"](e)
            target = lapic["START"].search(e.detail)
            active.pop(token, None)
            if token and target and target[1] == target[2] and target[3] == "ABS|HARD":
                active[token] = dict(start=e.ns, deadline=int(target[1]), tid=e.tid, function=callback)
                previous[e.tid] = ("arm", token)
                continue
        tag, token = previous.pop(e.tid, (None, None))
        if token not in active:
            continue
        arm = active[token]
        if arm["tid"] != e.tid or not 0 <= e.ns - arm["start"] <= 100_000:
            continue
        if tag == "arm" and e.name == "kvm_hv_timer_state" and e.detail == f"vcpu_id {cpus[e.tid]} hv_timer 0":
            previous[e.tid] = ("software", token)
        elif tag == "software" and e.name == "kvm_msr" and (m := MSR.fullmatch(e.detail)) and int(m[2], 16):
            require(owners.setdefault(token, e.tid) == e.tid, "KVM token shared across vCPUs")
            arm["msr"] = m[1]
    require(len(set(owners.values())) == len(owners), "ambiguous KVM timer owners")
    require(boundary == ["HOST_CAPTURE_BEGIN", "HOST_CAPTURE_END"], "missing trace boundaries")
    require("".join(b for b, _ in port) == "P" + symbols + "D", "incomplete KVM PIO sequence")
    return cpus, [e for _, e in port[1:-1]], irqs, timers


def associate(row, cpus, irqs, timers, begin, end, host):
    # Count logged injections, not distinct interrupts delivered to Linux.
    # Reinjections are included in each total and also broken out separately.
    during = [irq for irq in irqs if begin.ns <= irq.ns < end.ns]
    row.update(start_pio_ns=begin.ns, end_pio_ns=end.ns,
               vm_irq_events=len(during),
               vm_reinjections=sum("[reinjected]" in irq.detail for irq in during))
    # The UART can be serviced by a different vCPU. Require uniqueness across
    # the entire VM. A serial write does not identify the handler's CPU.
    row["end_pio_vcpu"] = cpus[end.tid]
    nearby = [irq for irq in irqs if 0 <= end.ns - irq.ns <= LIMIT]
    if len(nearby) != 1:
        return f"injections_{len(nearby)}"
    irq = nearby[0]
    if irq.detail != "IRQ 0xec":
        return "reinjection"
    arms = [h for h in timers if h["tid"] == irq.tid and 0 <= irq.ns - h["fire"] <= LIMIT]
    if len(arms) != 1:
        return f"arms_{len(arms)}"
    arm = arms[0]
    start, fire, due = arm["start"], arm["fire"], arm["deadline"]
    if start < row["start_raw_ns"]:
        return "preexisting_arm"
    # Translate the programmed deadline using sampled host clocks alone.
    # Do not substitute the observed callback time or the guest latency.
    mono_interval = due - host.interpolate(start)
    raw_due = host.linear(due, host.mono, host.middle)
    if mono_interval <= 0 or raw_due <= start:
        return "immediate_or_unresolved"
    stretch = raw_due - start - mono_interval
    shift = start + mono_interval - row["start_raw_ns"] - SECOND
    earlier = [ev for ev in during if ev.tid == irq.tid and ev.ns < start]
    row.update(vcpu=cpus[irq.tid], msr=arm["msr"], arm_raw_ns=start, fire_raw_ns=fire,
               vcpu_prearm_irq_events=len(earlier),
               vcpu_prearm_reinjections=sum("[reinjected]" in ev.detail for ev in earlier),
               mono_deadline_ns=due, raw_deadline_est_ns=raw_due,
               irq_raw_ns=irq.ns, fire_to_irq_ns=irq.ns-fire, irq_to_end_pio_ns=end.ns-irq.ns,
               base_late_ns=arm["base_late"], final_mono_ns=mono_interval,
               final_raw_est_ns=raw_due-start, stretch_est_ns=stretch,
               target_shift_est_ns=shift, deadline_late_est_ns=stretch+shift,
               guest_minus_est_ns=row["guest_late_ns"]-stretch-shift)
    if (settings := host.stable_settings(start, fire)):
        tick, freq = settings
        rate = (tick*HZ + freq/65536) / 1e6
        row.update(stable_tick_us=tick, stable_freq_scaled_ppm=freq,
                   stable_tick_stretch_ns=round(mono_interval*(1/rate-1)))
    return "candidate"


def load(trial, count):
    for name in ("clocksource.txt", "clocksource-after.txt"):
        require(field(trial, name) == "kvm-clock", "requires a kvm-clock trial")
    host = clocks["HostClocks"](trial)
    groups = oneshot_markers.read_markers(trial, count)
    markers = [m for group in groups for m in group]
    cpus, port, irqs, timers = trace_data(trial, "".join(m["marker"] for m in markers))
    for marker, pio in zip(markers, port, strict=True):
        require(-1000 <= int(marker["before_ns"])-pio.ns <= LIMIT, "KVM/QEMU marker mismatch")
    # Retain S/E as the interval endpoints for comparison with legacy
    # cases. Look up delivery at the FIRST handler marker (e if present).
    outer = [m for m in markers if m["marker"] in "SE"]
    endpoints = "Se" if len(groups[0]) == 4 else "SE"
    events = [e for m, e in zip(markers, port, strict=True) if m["marker"] in endpoints]
    return host, outer, cpus, events, irqs, timers


def cross_check(trial):
    """Compare against guest-confirmed nsleep arms. These archives use TMICT, not TSC deadlines."""
    count = (len((trial / "port.bin").read_bytes())-2)//2
    host, markers, cpus, port, irqs, timers = load(trial, count)
    eligible = selected = 0
    for source in tsv(trial / "nsleep-lapic.tsv"):
        if not source["host_program_raw_ns"]:
            continue
        eligible += 1
        i = int(source["seq"])-1
        row = {"start_raw_ns": int(markers[2*i]["before_ns"]), "guest_late_ns": int(source["guest_late_ns"])}
        if associate(row, cpus, irqs, timers, port[2*i], port[2*i+1], host) != "candidate":
            continue
        selected += 1
        require((row["vcpu"], row["arm_raw_ns"], row["fire_raw_ns"]) ==
                (int(source["cpu"]), int(source["host_program_raw_ns"]), int(source["host_fire_raw_ns"])),
                f"{trial} sample {i+1} differs from guest-confirmed timer")
    require(selected, "no candidate for cross-check")
    print(f"{trial}: selected {selected}/{eligible} reference sleeps, all selected arms agree")


def analyze(trial):
    samples = SHOT.findall(field(trial, "timers.tap"))
    require(len(samples) == len({s[:2] for s in samples}) == 12, "expected all 12 one-shots")
    host, markers, cpus, port, irqs, timers = load(trial, 12)
    rows = []
    for i, (name, mode, latency, verdict) in enumerate(samples):
        require((int(latency) >= BOUND) == (verdict == "FAILED"), "bad one-shot verdict")
        start, end = (int(m["before_ns"]) for m in markers[2*i:2*i+2])
        row = dict(seq=i+1, clock=name, mode=mode, guest_late_ns=int(latency),
                   start_raw_ns=start, end_raw_ns=end, raw_late_ns=end-start-SECOND)
        row["status"] = associate(row, cpus, irqs, timers, port[2*i], port[2*i+1], host)
        rows.append(row)
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with (trial / "oneshot-lapic.tsv").open("w", newline="", encoding="ascii") as stream:
        writer = csv.DictWriter(stream, fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    candidates = [r for r in rows if r["status"] == "candidate"]
    report = f"{trial}: {len(candidates)}/12 host-only LAPIC candidates"
    if candidates:
        error = median(abs(r["guest_minus_est_ns"]) for r in candidates)
        report += f", median absolute difference from guest {error/1e6:.3f} ms"
    print(report)
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check-nsleep", action="store_true", help="read archived nsleep trials with guest-confirmed arms")
    p.add_argument("trial", type=Path, nargs="+")
    args = p.parse_args()
    for directory in args.trial:
        if args.check_nsleep:
            cross_check(directory)
        else:
            analyze(directory)
