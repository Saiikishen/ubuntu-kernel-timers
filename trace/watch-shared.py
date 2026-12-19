"""Observe the guest's aligned x86 shared-memory stores from WSL's raw host clock."""

import argparse
import csv
import mmap
import struct
import sys
import time


WORDS = struct.Struct("<4I")
HEADER = ("marker", "index", "last_negative_before_ns", "first_positive_after_ns")


def watch(memory, samples, writer, raw_ns, timeout, pause):
    # Each individual aligned word belongs to its own publishing thread/process
    # contract. We never assume an atomic snapshot across the four words.
    before = raw_ns()
    old = WORDS.unpack_from(memory)
    if any(old):
        raise ValueError(f"backing words must start at zero, observed {old}")
    started = time.monotonic()
    seen = set()
    while time.monotonic() - started < timeout:
        time.sleep(pause)
        current_before = raw_ns()
        current = WORDS.unpack_from(memory)
        after = raw_ns()
        for position, marker in ((3, "R"), (0, "A"), (1, "B"), (2, "W")):
            val = current[position]
            if val == old[position]:
                continue
            if marker == "W":
                if val != old[position] + 1 or val > samples:
                    raise ValueError(f"wake ordinal jumped from {old[position]} to {val}")
                index = val
            else:
                if val != 1 or marker in seen:
                    raise ValueError(f"invalid {marker} flag transition {old[position]} -> {val}")
                seen.add(marker)
                index = 0
            # The preceding sample observed the old value at some point after
            # 'before'; the new value was read no later than 'after'.
            writer.writerow((marker, index, before, after))
        if current[2] == samples:
            if seen != {"R", "A", "B"}:
                raise ValueError("one or more probe-ready/arming transitions missing")
            return
        old, before = current, current_before
    raise TimeoutError(f"timed out with last shared-memory values {old}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backing_file")
    parser.add_argument("output_tsv")
    parser.add_argument("--samples", type=int, default=15)
    parser.add_argument("--interval-us", type=int, default=500)
    parser.add_argument("--timeout", type=float, default=180)
    args = parser.parse_args()
    if args.samples < 1 or args.interval_us <= 0 or args.timeout <= 0:
        parser.error("samples, interval and timeout must be positive")
    if not hasattr(time, "CLOCK_MONOTONIC_RAW"):
        parser.error("WSL CLOCK_MONOTONIC_RAW is required for the independent observation")
    try:
        with open(args.backing_file, "rb") as backing, \
                mmap.mmap(backing.fileno(), 16, access=mmap.ACCESS_READ) as memory, \
                open(args.output_tsv, "x", encoding="ascii", newline="", buffering=1) as out:
            writer = csv.writer(out, delimiter="\t", lineterminator="\n")
            writer.writerow(HEADER)
            watch(memory, args.samples, writer, lambda: time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW),
                  args.timeout, args.interval_us / 1e6)
    except (OSError, ValueError) as error:
        sys.exit(f"shared-memory capture failed: {error}")


if __name__ == "__main__":
    main()
