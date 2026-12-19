"""Resolve distro TIDs to host ftrace TIDs before the measured guest workload."""
import argparse
import ctypes
from pathlib import Path
import re
import signal


def write(path, text):
    path.write_text(str(text) + "\n")


def resolve(instance, vm, tids):
    event = instance / "events/signal/signal_generate"
    # SIGWINCH has an ignore default action. Abort if this user process has
    # installed a handler. This discovery runs well before arming the test.
    status = Path(f"/proc/{vm}/status").read_text()
    mask = int(re.search(r"^SigCgt:\s*(\w+)", status, re.M)[1], 16)
    if mask & (1 << (signal.SIGWINCH - 1)):
        raise RuntimeError("QEMU handles SIGWINCH, cannot use ignored-signal discovery")
    tgkill = ctypes.CDLL(None, use_errno=True).tgkill
    tgkill.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int]
    write(instance / "tracing_on", 1)
    try:
        write(instance / "trace_marker", "TIMERLAB_TID_DISCOVERY")
        marks = re.findall(r"-(\d+)\s+\[\d+\].*?tracing_mark_write: TIMERLAB_TID_DISCOVERY",
                           (instance / "trace").read_text())
        if len(marks) != 1:
            raise RuntimeError("could not identify host namespace discovery thread")
        write(event / "filter", f"common_pid == {int(marks[0])} && sig == {int(signal.SIGWINCH)}")
        write(event / "enable", 1)
        for vcpu, tid in enumerate(tids):
            if tgkill(vm, tid, signal.SIGWINCH):
                raise OSError(ctypes.get_errno(), "could not identify vCPU")
        records = re.findall(r"signal_generate: .*?comm=CPU (\d+)/KVM pid=(\d+) ",
                             (instance / "trace").read_text())
        if [int(v) for v, _ in records] != list(range(len(tids))):
            raise RuntimeError(f"missing or non-unique vCPU namespace mapping: {records}")
        if len({pid for _, pid in records}) != len(tids):
            raise RuntimeError("multiple vCPUs mapped to the same host TID")
        return [int(pid) for _, pid in records]
    finally:
        write(instance / "tracing_on", 0)
        write(event / "enable", 0)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("instance", type=Path)
    p.add_argument("vm", type=int)
    p.add_argument("tids", type=int, nargs="+")
    args = p.parse_args()
    print(*resolve(args.instance, args.vm, args.tids), sep="\n")
