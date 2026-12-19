"""Read WSL clock-discipline state and paired clocks without changing time."""
import argparse
import ctypes
from functools import lru_cache
import os
from pathlib import Path
import platform
import time


class Timeval(ctypes.Structure):
    _fields_ = [("seconds", ctypes.c_long), ("microseconds", ctypes.c_long)]


class Timex(ctypes.Structure):
    # x86-64 Linux <sys/timex.h>. Fields after tick are output space only.
    _fields_ = [("modes", ctypes.c_uint), ("offset", ctypes.c_long),
                ("freq", ctypes.c_long), ("maxerror", ctypes.c_long),
                ("esterror", ctypes.c_long), ("status", ctypes.c_int),
                ("constant", ctypes.c_long), ("precision", ctypes.c_long),
                ("tolerance", ctypes.c_long), ("time", Timeval),
                ("tick", ctypes.c_long), ("remaining", ctypes.c_byte * 256)]


@lru_cache(maxsize=1)
def timex_reader():
    if platform.machine() != "x86_64" or Timex.tick.offset != 88:
        raise RuntimeError("expected the x86-64 Linux timex ABI")
    query = ctypes.CDLL(None, use_errno=True).adjtimex
    query.argtypes = [ctypes.POINTER(Timex)]
    query.restype = ctypes.c_int
    return query


def read_timex():
    state = Timex()  # modes=0 is the query-only adjtimex operation.
    result = timex_reader()(ctypes.byref(state))
    if result < 0:
        raise OSError(ctypes.get_errno(), "read-only adjtimex query failed")
    return state, result


def snapshot(output, phase):
    source = Path("/sys/devices/system/clocksource/clocksource0/current_clocksource").read_text().strip()
    before = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    mono = time.monotonic_ns()
    state, result = read_timex()
    after = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    header = "phase raw_before_ns mono_ns raw_after_ns clocksource user_hz tick_us freq_scaled_ppm status return_code"
    values = (phase, before, mono, after, source, os.sysconf("SC_CLK_TCK"),
              state.tick, state.freq, state.status, result)
    with open(output, "a", encoding="ascii") as stream:
        if stream.tell() == 0:
            print(*header.split(), sep="\t", file=stream)
        print(*values, sep="\t", file=stream)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output")
    parser.add_argument("phase")
    args = parser.parse_args()
    snapshot(args.output, args.phase)
