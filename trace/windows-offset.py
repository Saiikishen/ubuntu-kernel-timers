"""Cross-timestamp a persistent WSL clock reader against Windows UTC and QPC."""
import argparse
import ctypes
import json
from pathlib import Path
import subprocess
import sys
import time


def peer():
    print(Path("/proc/sys/kernel/random/boot_id").read_text().strip(), flush=True)
    for line in sys.stdin:
        raw_before = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
        real = time.time_ns()
        mono = time.monotonic_ns()
        boot = time.clock_gettime_ns(time.CLOCK_BOOTTIME)
        raw_after = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
        print(line.strip(), raw_before, real, mono, boot, raw_after, sep="\t", flush=True)


def collect(args):
    precise = ctypes.WinDLL("kernel32").GetSystemTimePreciseAsFileTime
    precise.argtypes = [ctypes.POINTER(ctypes.c_uint64)]
    precise.restype = None
    stamp = ctypes.c_uint64()

    def utc():
        precise(ctypes.byref(stamp))
        return (stamp.value - 116444736000000000) * 100

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    # Invoke the same file through the Windows drive mount in the repository.
    target = ["-d", args.distro] if args.distro else []
    proc = subprocess.Popen(
        ["wsl.exe", *target, "--exec", "python3", "-B", "-u",
         "trace/windows-offset.py", "--peer"],
        cwd=Path(__file__).resolve().parent.parent,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
    )
    try:
        boot_id = proc.stdout.readline().strip()
        if len(boot_id) != 36:
            raise RuntimeError(f"Unexpected WSL reader boot ID: {boot_id!r}")
        metadata = {
            "wsl_boot_id": boot_id, "wsl_distro": args.distro,
            "period_s": args.period, "requested_duration_s": args.seconds,
            "qpc": vars(time.get_clock_info("perf_counter")),
            "utc": "GetSystemTimePreciseAsFileTime, converted to Unix ns"
        }
        with (out / "meta.json").open("x") as f:
            json.dump(metadata, f, indent=2)
            print(file=f)
        start = time.perf_counter()
        seq = 0
        with (out / "samples.tsv").open("x", buffering=1) as f:
            print("seq", "qpc_before_ns", "win_before_ns", "raw_before_ns",
                  "real_ns", "mono_ns", "boot_ns", "raw_after_ns", "win_after_ns",
                  "qpc_after_ns", sep="\t", file=f)
            while time.perf_counter() - start < args.seconds:
                if args.stop_file and args.stop_file.exists():
                    break
                q1 = time.perf_counter_ns()
                w1 = utc()
                proc.stdin.write(f"{seq}\n")
                proc.stdin.flush()
                row = proc.stdout.readline().rstrip().split("\t")
                w2 = utc()
                q2 = time.perf_counter_ns()
                if len(row) != 6 or row[0] != str(seq):
                    raise RuntimeError(f"Unexpected WSL reply: {row!r}")
                print(seq, q1, w1, *row[1:], w2, q2, sep="\t", file=f)
                seq += 1
                time.sleep(args.period)
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?")
    parser.add_argument("--seconds", type=float, default=300)
    parser.add_argument("--period", type=float, default=0.1)
    parser.add_argument("--distro", default="Ubuntu")
    parser.add_argument("--stop-file", type=Path)
    parser.add_argument("--peer", action="store_true")
    args = parser.parse_args()
    if args.peer:
        peer()
    elif args.output and args.seconds > 0 and args.period > 0:
        collect(args)
    else:
        parser.error("Provide an unused output directory and positive duration and period.")
