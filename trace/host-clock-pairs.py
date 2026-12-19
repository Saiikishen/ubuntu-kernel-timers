"""Bracket WSL CLOCK_MONOTONIC reads in the host ftrace mono_raw clock domain."""

import argparse
import csv
from importlib import import_module
import os
import time


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boot_pid", type=int)
    parser.add_argument("output")
    parser.add_argument("--without-timex", action="store_true", help="capture only the two host clocks")
    args = parser.parse_args()
    read_timex = None if args.without_timex else import_module("host-time").read_timex
    with open(args.output, "x", encoding="ascii", newline="", buffering=1) as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        fields = ["raw_before_ns", "mono_ns", "raw_after_ns"]
        if read_timex:
            fields.extend(("tick_us", "freq_scaled_ppm", "timex_raw_after_ns"))
        writer.writerow(fields)
        while True:
            low = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
            mono = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
            high = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
            values = [low, mono, high]
            if read_timex:
                state, _ = read_timex()
                values.extend((state.tick, state.freq, time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)))
            writer.writerow(values)
            if not os.path.exists(f"/proc/{args.boot_pid}"):
                break
            time.sleep(0.1)
