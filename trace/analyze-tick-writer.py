"""Join a requested WSL ADJ_TICK write to the kernel state used to recalculate time."""

import argparse
from bisect import bisect_right
import csv
from collections import Counter
from pathlib import Path
import re
import runpy


read_capture = runpy.run_path(str(Path(__file__).with_name("clock_trace.py")))["read_capture"]
HEADER = ("request_raw_ns", "apply_raw_ns", "task", "kernel_tid", "modes", "old_tick_us",
          "requested_tick_us", "applied_tick_us", "freq_scaled_ppm", "old_value_source")


def analyze(path, trial=None):
    begin, end, events = read_capture(path / "adjustments.txt", "TICK_CAPTURE")
    with (path/"samples.tsv").open(newline="") as stream:
        samples = list(csv.DictReader(stream, delimiter="\t"))
    if not samples:
        raise ValueError("no read-only tick samples")
    first = samples[0]
    floor = int(first["raw_after_ns"])
    previous, source = int(first["tick_us"]), "initial query"
    pend = {}
    matches = []
    applied_events = []
    other = Counter()
    for name, tid, ns, event, detail in events:
        values = {k:int(v) for k,v in re.findall(r"(\w+)=(-?\d+)", detail)}
        if event not in ("request", "apply") or "tick_us" not in values:
            raise ValueError("invalid tick probe record")
        if event == "request":
            if tid in pend or not values.get("modes", 0) & 0x4000 or "freq_scaled_ppm" not in values:
                raise ValueError("unmatched or unexpected ADJ_TICK write")
            pend[tid] = (ns, name, values)
            continue
        tick = values["tick_us"]
        if tid in pend:
            req, comm, v = pend.pop(tid)
            if (tick != v["tick_us"] or comm != name or not 0 <= ns-req <= 1_000_000):
                raise ValueError("request and applied kernel tick mismatch")
            prior = previous if ns >= floor or source == "preceding kernel recalculation" else ""
            matches.append((req, ns, name, tid, hex(v["modes"]), prior, v["tick_us"], tick,
                            v["freq_scaled_ppm"], source if prior != "" else "unavailable"))
        else:
            other[name] += 1
            if ns >= floor and tick != previous:
                raise ValueError("changed kernel tick without preceding ADJ_TICK event")
        applied_events.append((ns, tick))
        previous, source = tick, "preceding kernel recalculation"
    if pend:
        raise ValueError("unpaired tick write")
    exact = [r for r in matches if r[5:8] == (10000,9167,9167)]
    times = [t for t, _ in applied_events]
    verified = 0
    previous_end = begin - 1000
    for sample in samples:
        # Ftrace prints microseconds, so omit samples sharing that uncertainty
        # with a write. The timex query occurred somewhere in this raw interval.
        before, after = int(sample["raw_before_ns"]), int(sample["raw_after_ns"])
        if not previous_end <= before <= after <= end + 1000:
            raise ValueError("tick samples outside recording boundaries or out of order")
        previous_end = after
        start = bisect_right(times, before - 1000)
        if start != bisect_right(times, after + 1000):
            continue
        expected = applied_events[start - 1][1] if start else int(first["tick_us"])
        if int(sample["tick_us"]) != expected:
            raise ValueError("read-only timex state disagrees with the recorded tick history")
        if start:
            verified += 1
    with (path/"tick-writes.tsv").open("w", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(HEADER)
        writer.writerows(matches)
    if matches:
        print(f"{len(matches)} paired writes, {len(exact)} direct 10000-to-9167 transitions")
        print(f"{verified} read-only samples agree with the last unambiguous kernel recalculation")
    else:
        print(f"No ADJ_TICK writes observed during capture ({len(samples)} read-only samples)")
    print("Writer counts:", dict(Counter((r[2],r[3]) for r in matches)))
    print("Recalculations outside ADJ_TICK calls:", dict(other))
    if exact:
        print("First direct change:", exact[0])
    if trial is not None:
        with (trial/"nsleep-clock-samples.tsv").open(newline="") as stream:
            sleeps = [s for s in csv.DictReader(stream, delimiter="\t")
                      if int(s["length_ns"]) == 10**9 and s["mode"] in ("absolute","relative")]
        if not sleeps or floor > int(sleeps[0]["host_s_before_ns"]) or (
                int(samples[-1]["raw_before_ns"]) < int(sleeps[-1]["host_e_after_ns"])):
            raise ValueError("guest sleep calls fall outside this WSL writer capture")
        fields = ("seq","clock","mode","iteration","host_start_raw_ns","host_end_raw_ns")
        with (trial/"writer-during-sleep.tsv").open("w",newline="") as stream:
            writer = csv.writer(stream,delimiter="\t",lineterminator="\n")
            writer.writerow((*fields,*HEADER))
            for s in sleeps:
                for r in matches:
                    if int(s["host_s_after_ns"])+1000 < r[0] <= r[1] < int(s["host_e_before_ns"])-1000:
                        writer.writerow((*[s[k] for k in fields],*r))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--trial", type=Path, help="join a concurrent guest run from the same WSL boot")
    args=parser.parse_args()
    analyze(args.capture, args.trial)
