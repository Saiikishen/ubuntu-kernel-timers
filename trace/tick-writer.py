"""Observe WSL's adjtimex tick writers, kernel state and two clocks without setting the time."""

import argparse
import csv
import importlib
import os
from pathlib import Path
import platform
import re
import signal
import time


def append(path, line):
    fd = os.open(path, os.O_WRONLY | os.O_APPEND)
    try:
        os.write(fd, (line + "\n").encode())
    finally:
        os.close(fd)


def record(out, seconds, stop_file=None):
    timex = importlib.import_module("host-time")
    if platform.machine() != "x86_64" or timex.Timex.tick.offset != 88 or timex.Timex.freq.offset != 16:
        raise ValueError("requires verified x86-64 timex argument offsets")
    root = Path("/sys/kernel/tracing")
    group = f"ticklab_{os.getpid()}"
    instance = root / "instances" / group
    registry = root / "kprobe_events"
    out.mkdir(parents=True, exist_ok=False)
    instance.mkdir()
    added = []
    try:
        (instance/"tracing_on").write_text("0")
        (instance/"trace_clock").write_text("mono_raw")
        (instance/"buffer_size_kb").write_text("128")
        # __do_adjtimex receives the kernel copy of the native timex struct,
        # after the kernel has checked write permissions and parameter ranges.
        probes = {"request": "__do_adjtimex modes=+0(%di):u32 tick_us=+88(%di):s64 freq_scaled_ppm=+16(%di):s64",
                  "apply": "ntp_update_frequency tick_us=@tick_usec:u64"}
        for event, spec in probes.items():
            append(registry, f"p:{group}/{event} {spec}")
            added.append(event)
            directory = instance/"events"/group/event
            if event == "request":
                # Keep writes including ADJ_TICK. Queries including our own have modes=0.
                (directory/"filter").write_text("modes & 16384")
            (directory/"enable").write_text("1")
        (out/"host.txt").write_text(f"kernel={platform.release()}\nboot_id=" +
                                    Path("/proc/sys/kernel/random/boot_id").read_text() +
                                    f"trace_clock={(instance/'trace_clock').read_text().strip()}\n")
        (instance/"tracing_on").write_text("1")
        (instance/"trace_marker").write_text("TICK_CAPTURE_BEGIN")
        print(f"Capturing in {out} for at most {seconds} raw seconds", flush=True)
        ns = time.clock_gettime_ns
        raw = time.CLOCK_MONOTONIC_RAW
        end = ns(raw) + int(seconds * 1e9)
        with (out/"samples.tsv").open("x", buffering=1) as stream:
            writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
            writer.writerow(("raw_before_ns","mono_ns","raw_after_ns","tick_us","freq_scaled_ppm","state"))
            stop = stop_file or out / "stop"
            while ns(raw) < end and not stop.exists():
                before = ns(raw)
                mono = time.monotonic_ns()
                state, state_code = timex.read_timex()
                after = ns(raw)
                writer.writerow((before, mono, after, state.tick, state.freq, state_code))
                time.sleep(.1)
        (instance/"trace_marker").write_text("TICK_CAPTURE_END")
        (instance/"tracing_on").write_text("0")
        # Ftrace's kprobe prefix contains function addresses on some builds.
        # Keep the event fields and numeric clock values, removing that prefix.
        trace = (instance/"trace").read_text()
        (out/"adjustments.txt").write_text(re.sub(r"((?:request|apply): )\([^)]*\) ", r"\1", trace))
        stats = "".join(f"{p.parent.name}\n{p.read_text()}" for p in sorted((instance/"per_cpu").glob("*/stats")))
        (out/"stats.txt").write_text(stats)
        if re.search(r"^(?:overrun|commit overrun|dropped events):\s*[1-9]", stats, re.M):
            raise ValueError("host trace lost records")
    finally:
        (instance/"tracing_on").write_text("0")
        instance.rmdir()
        for event in reversed(added):
            append(registry, f"-:{group}/{event}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seconds", type=int, default=480)
    parser.add_argument("--stop-file", type=Path)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 3600:
        parser.error("seconds must be 1 to 3600")
    def terminate(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, terminate)
    record(args.output, args.seconds, args.stop_file)
