"""Count a live offset-steps injection probe for Ubuntu's timesyncd service PID."""
import argparse
import ctypes
import os
from pathlib import Path
import platform
import struct
import subprocess
import time


def observe(output, seconds):
    if platform.machine() != "x86_64":
        raise ValueError("requires Linux x86-64 perf_event_open ABI")
    pid = int(subprocess.check_output(["systemctl", "show", "-p", "MainPID", "--value", "systemd-timesyncd"]))
    proc = Path(f"/proc/{pid}")
    candidates = list(Path("/sys/kernel/tracing/events").glob("offsetlab_*/inject_offset/id"))
    if len(candidates) != 1:
        raise ValueError("start exactly one offset-steps.py recorder first")
    event_id = int(candidates[0].read_text())
    # PERF_ATTR_SIZE_VER0, PERF_TYPE_TRACEPOINT; default enabled counting,
    # no call stacks, addresses or payloads. pid>0 and cpu=-1 select one task.
    attr = ctypes.create_string_buffer(64)
    struct.pack_into("IIQ", attr, 0, 2, 64, event_id)
    libc = ctypes.CDLL(None, use_errno=True)
    fd = libc.syscall(298, ctypes.byref(attr), pid, -1, -1, 8)
    if fd < 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))
    now = lambda: time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    try:
        with output.open("x", buffering=1) as stream:
            print("boot_id=" + Path("/proc/sys/kernel/random/boot_id").read_text().strip(), file=stream)
            print(f"unit=systemd-timesyncd.service\nMainPID={pid}\nexe={os.readlink(proc/'exe')}\n" +
                  f"comm={(proc/'comm').read_text().strip()}\nevent=inject_offset", file=stream)
            print("previous_read_raw_ns\tread_end_raw_ns\tcumulative_count", file=stream)
            end = now() + seconds * 10**9
            previous = now()
            last_count = None
            while True:
                before = now()
                count, = struct.unpack("Q", os.read(fd, 8))
                current = now()
                if last_count != count or current >= end:
                    print(f"{previous}\t{current}\t{count}", file=stream)
                if current >= end:
                    break
                last_count = count
                previous = before
                time.sleep(.05)
    finally:
        os.close(fd)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seconds", type=int, default=80, choices=range(1, 3601), metavar="1..3600")
    args = parser.parse_args()
    observe(args.output, args.seconds)
