"""Sample the Linux host scheduler counters of the vCPU threads in one QEMU VM."""

import argparse
import csv
import os
from pathlib import Path
import re
import signal
import time


FIELDS = ("mono_ns", "phase", "vcpu", "tid", "runtime_ns", "wait_ns",
          "timeslices", "sched_schedstats", "status")
VCPU = re.compile(r"CPU (\d+)/(?:KVM|TCG)")
START = re.compile(rb"^# selftests: timers: (nsleep-lat|set-timer-lat)$")
END = re.compile(rb"^(?:not )?ok \d+ (?:- )?selftests: timers: (?:nsleep-lat|set-timer-lat)\b")


class SerialPhase:
    def __init__(self, path):
        self.path = path
        self.offset = 0
        self.phase = "boot"

    def read(self):
        # Read only new complete lines, retaining a partial final line for next time.
        try:
            stream = self.path.open("rb")
        except FileNotFoundError:
            return self.phase
        with stream:
            stream.seek(self.offset)
            for line in stream:
                if not line.endswith(b"\n"):
                    break
                self.offset += len(line)
                line = line.rstrip(b"\r\n")
                start = START.match(line)
                if start:
                    self.phase = start[1].decode("ascii")
                elif END.match(line):
                    self.phase = "between"
        return self.phase


def start_ticks(process):
    # comm may contain spaces or parentheses; field 22 is starttime.
    return (process / "stat").read_text().rsplit(")", 1)[1].split()[19]


def match_pidfile(process, pidfile):
    args = (process / "cmdline").read_bytes().split(b"\0")
    if b"-pidfile" not in args:
        return False
    index = args.index(b"-pidfile") + 1
    if index >= len(args) or not args[index]:
        return False
    specified = Path(os.fsdecode(args[index]))
    if not specified.is_absolute():
        specified = (process / "cwd").resolve(strict=True) / specified
    return specified.resolve() == pidfile.resolve()


def vcpu_samples(process, now, phase, switch):
    for task in (process / "task").iterdir():
        try:
            match = VCPU.fullmatch((task / "comm").read_text().strip())
        except (FileNotFoundError, ProcessLookupError):
            continue
        if not match:
            continue
        try:
            runtime, wait, slices = map(int, (task / "schedstat").read_text().split())
            if slices > 0:
                status = "observed"
            elif runtime == wait == slices == 0:
                status = "all-zero"
            else:
                status = "no-timeslices"
        except (OSError, ValueError):
            runtime, wait, slices, status = "", "", "", "unavailable"
        yield now, phase, match[1], task.name, runtime, wait, slices, switch, status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pidfile", type=Path)
    parser.add_argument("serial_log", type=Path)
    parser.add_argument("output_tsv", type=Path)
    args = parser.parse_args()
    running = True

    def stop(_signal, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    phase = SerialPhase(args.serial_log)
    try:
        switch = Path("/proc/sys/kernel/sched_schedstats").read_text().strip()
    except OSError:
        switch = "unknown"
    captured = False
    with args.output_tsv.open("x", newline="", encoding="ascii") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(FIELDS)
        deadline = time.monotonic() + 60
        process = None
        while running and time.monotonic() < deadline:
            try:
                pid = int(args.pidfile.read_text())
                candidate = Path("/proc") / str(pid)
                identity = start_ticks(candidate)
                if not match_pidfile(candidate, args.pidfile):
                    raise ValueError("QEMU -pidfile argument differs")
                process = candidate
                break
            except (OSError, ValueError, IndexError):
                time.sleep(0.1)
        while running and process is not None:
            try:
                if start_ticks(process) != identity:
                    break
                for row in vcpu_samples(process, time.monotonic_ns(), phase.read(), switch):
                    writer.writerow(row)
                    captured = True
                stream.flush()
            except (FileNotFoundError, ProcessLookupError):
                break
            time.sleep(1)
        if not captured:
            writer.writerow((time.monotonic_ns(), phase.phase, "", "", "", "", "", switch,
                             "no-vcpu-samples"))


if __name__ == "__main__":
    main()
