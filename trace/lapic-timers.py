"""Reconstruct WSL's programmed software LAPIC hrtimer deadlines and firings."""

import argparse
from bisect import bisect_left
from collections import defaultdict
import csv
from dataclasses import dataclass
import gzip
from pathlib import Path
import re


FIELDS = (
    "vcpu", "tid", "timer_token", "program_method", "start_raw_ns", "program_mono_ns",
    "expires_mono_ns", "expire_raw_ns", "expire_base_mono_ns", "base_late_ns",
    "programmed_raw_estimate_ns", "callback_late_estimate_ns", "clock_sample_span_ns",
    "sampled_raw_minus_mono_spread_ns",
    "tmict_count", "guest_interval_from_count_ns", "host_programmed_mono_interval_ns",
    "host_programmed_raw_interval_ns", "raw_minus_mono_programmed_interval_ns",
)
LINE = re.compile(
    r"^\s*.*?-(\d+)\s+(?:\(\s*[^)]*\)\s+)?\[\d+\]\s+[^:]*?\s+"
    r"(\d+)\.(\d+):\s+(\w+):\s*(.*?)\s*$"
)
HRTIMER = re.compile(r"hrtimer=(\S+) function=(.+?) (?:expires|now)=")
START = re.compile(r"expires=(\d+) softexpires=(\d+) mode=(\S+)")


def read_tsv(path):
    with path.open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


class ClockPairs:
    """Interpolate sampled RAW-minus-MONO offsets. No extrapolation at the ends."""

    def __init__(self, path):
        rows = read_tsv(path)
        self.mono = [int(r["mono_ns"]) for r in rows]
        self.low = [int(r["raw_before_ns"]) - m for r, m in zip(rows, self.mono)]
        self.high = [int(r["raw_after_ns"]) - m for r, m in zip(rows, self.mono)]
        if any(a >= b for a, b in zip(self.mono, self.mono[1:])) or any(
                lo > hi for lo, hi in zip(self.low, self.high)):
            raise ValueError("host clock pairs out of order")
        self.raw = [m + (lo + hi) // 2 for m, lo, hi in zip(self.mono, self.low, self.high)]
        if any(a >= b for a, b in zip(self.raw, self.raw[1:])):
            raise ValueError("host RAW samples out of order")

    def offset(self, t, coordinate):
        end = bisect_left(coordinate, t)
        if not 0 < end < len(coordinate):
            return None, None, None
        first = end - 1
        span = coordinate[end] - coordinate[first]
        left = (self.low[first] + self.high[first]) // 2
        right = (self.low[end] + self.high[end]) // 2
        interpolated = left + (t - coordinate[first]) * (right - left) // span
        spread = max(self.high[first], self.high[end]) - min(self.low[first], self.low[end])
        return interpolated, span, spread


@dataclass
class Event:
    tid: int
    ns: int
    name: str
    detail: str


def events(path):
    with gzip.open(path, "rt", encoding="utf8", errors="replace") as stream:
        for line in stream:
            if "LOST" in line and "EVENTS" in line:
                raise ValueError("host trace reports lost events")
            m = LINE.match(line)
            if m:
                tid, sec, frac, event, detail = m.groups()
                yield Event(int(tid), int(sec) * 10**9 + int(frac.ljust(9, "0")), event, detail)


def token_and_function(event):
    m = HRTIMER.search(event.detail)
    if not m:
        raise ValueError(f"could not parse host hrtimer event: {event.detail}")
    token, function = m.groups()
    if not re.fullmatch(r"(?:0x)?[0-9a-fA-F]+", token) or not int(token, 16):
        return None, function
    return token, function


def guest_lapic_scaling(trial):
    settings = {}
    timer_list = trial / "guest-timer-list.txt"
    if not timer_list.is_file():
        return settings
    for block in re.split(r"Per CPU device:\s*", timer_list.read_text())[1:]:
        cpu = int(block.splitlines()[0])
        if (m := re.search(r"Clock Event Device: lapic\n(?:[^\n]*\n)*? mult:\s+(\d+)\n"
                           r" shift:\s+(\d+)\n", block)):
            settings[cpu] = int(m[1]), int(m[2])
    return settings


def identify_timers(trace, vcpus):
    # WSL's KVM module can omit local callback symbols. On this KVM version
    # a TMICT write starts the per-vCPU MONOTONIC timer in ABS|HARD mode.
    # Require a unique candidate in the same register-handling interval, a
    # stable owner and function, and no competing IDs for this vCPU.
    known = defaultdict(set)
    candidates = {}
    for e in events(trace):
        if e.tid not in vcpus:
            continue
        if e.name == "kvm_apic" and "apic_write APIC_TMICT" in e.detail:
            candidates.pop(e.tid, None)
            count = re.search(r"= (0x[0-9a-fA-F]+)", e.detail)
            if count and int(count[1], 16):
                candidates[e.tid] = []
        elif e.name == "hrtimer_start":
            token, function = token_and_function(e)
            if token and (function.split()[0] == "apic_timer_fn" or
                          (e.tid in candidates and e.detail.endswith("mode=ABS|HARD"))):
                identity = (token, function)
                if function.split()[0] == "apic_timer_fn":
                    known[e.tid, identity].add("symbol")
                if e.tid in candidates:
                    candidates[e.tid].append(identity)
        elif e.name in ("kvm_hv_timer_state", "kvm_entry", "kvm_exit", "kvm_userspace_exit"):
            armed = candidates.pop(e.tid, [])
            if len(armed) == 1:
                if e.name == "kvm_hv_timer_state":
                    state = re.fullmatch(r"vcpu_id ([0-9a-fA-F]+) hv_timer 0", e.detail)
                    if state and int(state[1], 16) == vcpus[e.tid]:
                        known[e.tid, armed[0]].add("tmict_sw_timer")
                elif e.name == "kvm_entry":
                    known[e.tid, armed[0]].add("tmict_before_reentry")
    owners = {}
    for (tid, (token, function)), evidence in known.items():
        others = [pair for (other_tid, pair) in known if other_tid == tid and pair[0] != token]
        if others or token in owners:
            raise ValueError("ambiguous LAPIC timer identities or timer shared between vCPUs")
        method = next(k for k in ("symbol", "tmict_sw_timer", "tmict_before_reentry") if k in evidence)
        owners[token] = (tid, function, method)
    return owners


def reconstruct(trial):
    if "[mono_raw]" not in (trial / "host-clock.txt").read_text():
        raise ValueError("host trace must use mono_raw")
    stats = (trial / "host-trace-stats.txt").read_text()
    losses = re.findall(r"^(?:overrun|commit overrun|dropped events):\s*(\d+)", stats, re.M)
    if not losses or any(map(int, losses)):
        raise ValueError("host trace reports loss or lacks buffer statistics")
    vcpus = {int(r["tid"]): int(r["vcpu"]) for r in read_tsv(trial / "host-vcpus.tsv")}
    trace = trial / "host-trace.txt.gz"
    clocks = ClockPairs(trial / "host-clock-pairs.tsv")
    scaling = guest_lapic_scaling(trial)
    owners = identify_timers(trace, vcpus)
    active = {}
    counts = {}
    rows = []
    for e in events(trace):
        if e.name == "kvm_apic" and "apic_write APIC_TMICT" in e.detail:
            counts[e.tid] = int(e.detail.split()[-1], 16)
        elif e.name in ("kvm_entry", "kvm_exit", "kvm_userspace_exit", "kvm_hv_timer_state"):
            counts.pop(e.tid, None)
        if e.name not in ("hrtimer_start", "hrtimer_expire_entry"):
            continue
        token, function = token_and_function(e)
        if token not in owners:
            continue
        tid, expected_func, method = owners[token]
        if function != expected_func:
            raise ValueError("identified timer token changed callback function")
        if e.name == "hrtimer_start":
            target = START.search(e.detail)
            if not target or target[1] != target[2]:
                raise ValueError("LAPIC hrtimer with unrecognized deadline or nonzero slack")
            active[token] = e.ns, int(target[1]), counts.pop(e.tid, None)
            continue
        # A timer can restart internally without an observed new target. Do
        # not blindly apply the last explicit arm to its second expiration.
        arm = active.pop(token, None)
        if arm is None:
            continue
        start, deadline, count = arm
        now = int(re.search(r"\bnow=(\d+)", e.detail)[1])
        if now < deadline:
            raise ValueError("observed LAPIC expiry before its paired programmed MONOTONIC deadline")
        offset, span, spread = clocks.offset(deadline, clocks.mono)
        start_offset, _, _ = clocks.offset(start, clocks.raw)
        raw_deadline = deadline + offset if offset is not None else None
        raw_interval = raw_deadline - start if raw_deadline is not None else None
        mono_start = start - start_offset if start_offset is not None else None
        mono_interval = deadline - mono_start if mono_start is not None else None
        # The inverse of the Linux clock-event ns-to-ticks conversion is a
        # nominal interval; the guest may have clamped or rounded its request.
        guest_interval = None
        if count and vcpus[tid] in scaling:
            mult, shift = scaling[vcpus[tid]]
            guest_interval = (count << shift) // mult
        rows.append({
            "vcpu": vcpus[tid], "tid": tid, "timer_token": token, "program_method": method,
            "start_raw_ns": start, "program_mono_ns": mono_start, "expires_mono_ns": deadline,
            "expire_raw_ns": e.ns, "expire_base_mono_ns": now, "base_late_ns": now - deadline,
            "programmed_raw_estimate_ns": raw_deadline,
            "callback_late_estimate_ns": e.ns - raw_deadline if raw_deadline is not None else None,
            "clock_sample_span_ns": span, "sampled_raw_minus_mono_spread_ns": spread,
            "tmict_count": count, "guest_interval_from_count_ns": guest_interval,
            "host_programmed_mono_interval_ns": mono_interval,
            "host_programmed_raw_interval_ns": raw_interval,
            "raw_minus_mono_programmed_interval_ns": (
                raw_interval - mono_interval if raw_interval is not None and mono_interval is not None else None
            ),
        })
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    args = parser.parse_args()
    rows = reconstruct(args.trial)
    if not rows:
        parser.exit(1, "No uniquely matched WSL LAPIC hrtimer arms and firings in this trial.\n")
    with (args.trial / "host-lapic.tsv").open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, FIELDS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} matched WSL LAPIC hrtimer starts and expirations")


if __name__ == "__main__":
    main()
