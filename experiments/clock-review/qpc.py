"""Bracket WSL clock reads with Windows QueryPerformanceCounter."""
import argparse
import csv
import subprocess
import sys
import time
from pathlib import Path

SAMPLER = """
import pathlib, runpy, sys, time
read = runpy.run_path('trace/host-time.py')['read_timex']
boot = pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip()
for line in sys.stdin:
    a = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    m = time.monotonic_ns()
    b = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    tx, _ = read()
    print(boot, a, m, b, tx.tick, tx.freq, flush=True)
"""


def bounds(first, last):
    if first["boot_id"] != last["boot_id"]:
        raise ValueError("cross-boot clock comparison")

    def diff(end, start):
        return int(last[end]) - int(first[start])

    raw_min = diff("raw_before_ns", "raw_after_ns")
    raw_max = diff("raw_after_ns", "raw_before_ns")
    qmin = diff("qpc_before_ns", "qpc_after_ns")
    qmax = diff("qpc_after_ns", "qpc_before_ns")
    if raw_max < raw_min or qmax < qmin or min(raw_min, qmin) <= 0:
        raise ValueError("unusable clock brackets")
    mono = diff("mono_ns", "mono_ns")
    return dict(seconds=[qmin/1e9, qmax/1e9],
                raw_ms_per_qpc_s=[1000*raw_min/qmax, 1000*raw_max/qmin],
                mono_ms_per_qpc_s=[1000*mono/qmax, 1000*mono/qmin])


def measure(dest, samples, distro):
    if sys.platform != "win32" or "QueryPerformanceCounter" not in time.get_clock_info("perf_counter").implementation:
        raise ValueError("Run the observer in Windows Python")
    root = Path(__file__).resolve().parents[2]
    with dest.open("x", encoding="ascii", newline="") as stream, subprocess.Popen(
            ["wsl.exe", "-d", distro, "--exec", "python3", "-Bu", "-c", SAMPLER],
            cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow("qpc_before_ns qpc_after_ns boot_id raw_before_ns mono_ns raw_after_ns tick_us freq_scaled_ppm".split())
        try:
            for i in range(samples + 1):
                start = time.perf_counter_ns()
                child.stdin.write(b"?\n")
                child.stdin.flush()
                payload = child.stdout.readline()
                end = time.perf_counter_ns()
                fields = payload.decode("ascii").split()
                if len(fields) != 6:
                    raise RuntimeError("invalid or interrupted WSL clock stream")
                if i:
                    writer.writerow([start, end, *fields])
                    stream.flush()
                if i < samples:
                    time.sleep(0.5)
        finally:
            child.stdin.close()
            child.wait(timeout=10)
        if child.returncode:
            raise RuntimeError("WSL sampler failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--samples", type=int, default=120)
    parser.add_argument("--distro", default="Ubuntu")
    args = parser.parse_args()
    if args.samples < 2:
        parser.error("need two or more samples")
    measure(args.output, args.samples, args.distro)
    with args.output.open(encoding="ascii") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    print(bounds(rows[0], rows[-1]))
