"""Load the existing trace readers and validate the shared Linux clock stream."""
from functools import cache
import runpy
import sys
from threading import Lock

from . import ROOT


_LOAD_LOCK = Lock()


@cache
def load(name):
    """Run a bundled analyzer with its normal sibling imports, never capture code."""
    if name not in ("analyze-nsleep-clocks.py", "analyze-oneshot.py"):
        raise ValueError("unknown Linux trace reader")
    directory = ROOT / "trace"
    # run_path temporarily mutates sys.modules and sys.argv. Serialize the two
    # readers even when a pair of guest boots completes at the same instant.
    with _LOAD_LOCK:
        sys.path.insert(0, str(directory))
        try:
            return runpy.run_path(str(directory / name))
        finally:
            sys.path.pop(0)


def check_clocks(host, markers):
    """Require complete RAW brackets and a consistent optional adjtimex stream."""
    if not markers or any(len(m["marker"]) != 1 for m in markers):
        raise ValueError("incomplete measurement markers")
    if not (host.high[0] < int(markers[0]["before_ns"]) <=
            int(markers[-1]["after_ns"]) < host.low[-1]):
        raise ValueError("Linux host clock samples do not cover the measurement")
    if host.tick:
        if len(host.tick) != len(host.low):
            raise ValueError("incomplete Linux host tick samples")
        for i, (end, tick, _) in enumerate(host.tick):
            if tick <= 0 or end < host.high[i] or (i + 1 < len(host.low) and end > host.low[i + 1]):
                raise ValueError("invalid Linux host tick sample")
