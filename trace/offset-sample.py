"""Measure WSL system time against the Hyper-V PTP clock without changing either."""
import argparse
import csv
import fcntl
import importlib
import json
import math
import os
from pathlib import Path
import platform
import struct
import time


read_timex = importlib.import_module("host-time").read_timex


def raw_ns():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)


def probe_ioctl(fd, number, size, sample_count=0):
    # x86-64 Linux _IOWR('=', number, struct) from <linux/ptp_clock.h>.
    data = bytearray(size)
    if sample_count:
        struct.pack_into("=I", data, 0, sample_count)
    try:
        fcntl.ioctl(fd, (3 << 30) | (size << 16) | (ord("=") << 8) | number, data)
    except OSError as err:
        return {"errno": err.errno, "message": err.strerror}
    start = 16 if sample_count else 0
    times = [struct.unpack_from("=qI", data, start + 16 * i) for i in range(3)]
    return {"clock_readings_ns": [sec * 10**9 + ns for sec, ns in times]}


def measure(output, seconds, hz, tries, stop_file=None):
    device = Path("/dev/ptp_hyperv").resolve()
    name = Path("/sys/class/ptp", device.name, "clock_name").read_text().strip()
    if name != "hyperv":
        raise RuntimeError(f"Expected Hyper-V PHC, got {name!r} at {device}")
    output.mkdir(parents=True, exist_ok=True)
    fd = os.open(device, os.O_RDONLY)
    try:
        clock_id = ((~fd) << 3) | 3
        metadata = dict(kernel=platform.release(), device=str(device), clock_name=name,
                        boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                        clocksource=Path("/sys/devices/system/clocksource/clocksource0/current_clocksource").read_text().strip(),
                        seconds=seconds, hz=hz, tries=tries, user_hz=os.sysconf("SC_CLK_TCK"),
                        ptp_sys_offset_precise=probe_ioctl(fd, 8, 64),
                        ptp_sys_offset_extended=probe_ioctl(fd, 9, 1216, 1))
        with (output / "metadata.json").open("x") as meta:
            json.dump(metadata, meta, indent=2)
            meta.write("\n")
        with (output / "samples.tsv").open("x", newline="") as stream:
            writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
            writer.writerow("epoch trial raw_before_ns mono_before_ns real_before_ns phc_ns real_after_ns mono_after_ns raw_after_ns tick_us freq_scaled_ppm errno".split())
            start = raw_ns()
            period = round(10**9 / hz)
            epoch = 0
            while raw_ns() - start < seconds * 10**9:
                if stop_file and stop_file.exists():
                    break
                state, _ = read_timex()
                for trial in range(tries):
                    err = 0
                    r0 = raw_ns()
                    m0 = time.monotonic_ns()
                    t0 = time.time_ns()
                    try:
                        phc = time.clock_gettime_ns(clock_id)
                    except OSError as exc:
                        phc, err = "", exc.errno
                    t1 = time.time_ns()
                    m1 = time.monotonic_ns()
                    r1 = raw_ns()
                    writer.writerow((epoch, trial, r0, m0, t0, phc, t1, m1, r1,
                                     state.tick, state.freq, err))
                stream.flush()
                epoch = max(epoch + 1, (raw_ns() - start) // period + 1)
                time.sleep(max(0, (start + epoch * period - raw_ns()) / 10**9))
    finally:
        os.close(fd)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seconds", type=float, default=300)
    parser.add_argument("--stop-file", type=Path)
    parser.add_argument("--hz", type=float, default=10)
    parser.add_argument("--tries", type=int, default=3)
    args = parser.parse_args()
    if not (math.isfinite(args.seconds) and args.seconds > 0 and 0 < args.hz <= 10**9 and args.tries > 0):
        parser.error("expected positive finite seconds, hz up to 1 GHz, and at least one trial")
    measure(args.output, args.seconds, args.hz, args.tries, args.stop_file)
