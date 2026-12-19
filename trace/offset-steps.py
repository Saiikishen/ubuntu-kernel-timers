"""Trace Hyper-V PHC anchors and WSL realtime adjustments for a bounded interval."""
import argparse
import importlib
import os
from pathlib import Path
import platform
import re
import signal
import time


def public_events(records):
    # Ignore input struct members that the caller did not set for this mode.
    # Such members may contain uninitialized userspace values.
    kept = []
    for line in records.splitlines():
        line = re.sub(r"(: [a-z_]+: )\([^\n]*?\)(?: |$)", r"\1", line)
        match = re.search(r"(: discipline: )modes=(\d+)", line)
        if match:
            modes = int(match.group(2))
            meaningful = {"offset": bool(modes & 1) and modes != 0xa001,
                          "freq_scaled_ppm": bool(modes & 2), "tick_us": bool(modes & 0x4000),
                          "sec": bool(modes & 0x100), "subsec": bool(modes & 0x100)}
            fields = [item for item in line[match.end():].split() if meaningful.get(item.split("=")[0])]
            line = " ".join([line[:match.end()], *fields])
        kept.append(line.rstrip())
    return "\n".join(kept) + "\n"


def trace(output, seconds, stop_file=None):
    timex = importlib.import_module("host-time")
    append = importlib.import_module("tick-writer").append
    if platform.machine() != "x86_64" or timex.Timex.time.offset != 72:
        raise ValueError("requires x86-64 Linux timex and probe ABI")
    probes = {
        "set_wall": ("p", "do_settimeofday64 sec=+0(%di):s64 nsec=+8(%di):s64"),
        "set_wall_ret": ("r", "do_settimeofday64 status=$retval:s32"),
        "inject_offset": ("p", "timekeeping_inject_offset sec=+0(%di):s64 nsec=+8(%di):s64"),
        "inject_offset_ret": ("r", "timekeeping_inject_offset status=$retval:s32"),
        "discipline": ("p", "__do_adjtimex modes=+0(%di):u32 offset=+8(%di):s64 freq_scaled_ppm=+16(%di):s64 tick_us=+88(%di):s64 sec=+72(%di):s64 subsec=+80(%di):s64"),
        "sleep_inject": ("p", "timekeeping_inject_sleeptime64 sec=+0(%di):s64 nsec=+8(%di):s64"),
        "clocksource_notify": ("p", "timekeeping_notify"),
        "suspend": ("p", "timekeeping_suspend"),
        "resume": ("p", "timekeeping_resume"),
    }
    # Only this build's drivers/hv/hv_util.c layout has been verified. Avoid
    # dereferencing the private Hyper-V struct on other kernel releases.
    if platform.release() == "6.6.87.2-microsoft-standard-WSL2":
        probes["hv_anchor"] = ("r", "timesync_onchannelcallback host_100ns=@host_ts:u64 ref_100ns=@host_ts+8:u64")
        probes["hv_sync_work"] = ("p", "hv_set_host_time")
    root = Path("/sys/kernel/tracing")
    group = f"offsetlab_{os.getpid()}"
    instance = root / "instances" / group
    registry = root / "kprobe_events"
    source = Path("/sys/devices/system/clocksource/clocksource0/current_clocksource")
    output.mkdir(parents=True, exist_ok=False)
    added = []
    instance.mkdir()
    try:
        (instance / "tracing_on").write_text("0")
        (instance / "trace_clock").write_text("mono_raw")
        (instance / "buffer_size_kb").write_text("128")
        for event, (kind, spec) in probes.items():
            append(registry, f"{kind}:{group}/{event} {spec}")
            added.append(event)
            directory = instance / "events" / group / event
            if event == "discipline":
                (directory / "filter").write_text("modes != 0")
            (directory / "enable").write_text("1")
        metadata = output / "host.txt"
        implicit = Path("/sys/module/hv_utils/parameters/timesync_implicit")
        metadata.write_text(f"kernel={platform.release()}\nboot_id=" +
                            Path("/proc/sys/kernel/random/boot_id").read_text() +
                            f"trace_clock={(instance/'trace_clock').read_text().strip()}\n" +
                            f"clocksource_start={source.read_text().strip()}\n" +
                            f"hv_private_probes={'hv_anchor' in probes}\n" +
                            f"timesync_implicit={implicit.read_text().strip() if implicit.exists() else 'unavailable'}\n")
        (instance / "tracing_on").write_text("1")
        (instance / "trace_marker").write_text("CLOCK_OFFSET_BEGIN")
        print(f"Observing clock changes in {output} for {seconds} RAW seconds", flush=True)
        now = lambda: time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
        end = now() + seconds * 10**9
        while (remaining := end - now()) > 0:
            if stop_file and stop_file.exists():
                break
            time.sleep(min(.5, remaining / 10**9))
        (instance / "trace_marker").write_text("CLOCK_OFFSET_END")
        (instance / "tracing_on").write_text("0")
        # Keep field values, actor, timestamp and CPU. Drop kprobe IP prefixes.
        (output / "events.txt").write_text(public_events((instance / "trace").read_text()))
        stats = "".join(f"{p.parent.name}\n{p.read_text()}" for p in sorted((instance/"per_cpu").glob("*/stats")))
        (output / "stats.txt").write_text(stats)
        profile = root / "kprobe_profile"
        if profile.exists():
            with (output / "probe-profile.tsv").open("x") as stream:
                print("probe\thits\tmisses", file=stream)
                for line in profile.read_text().splitlines():
                    name, hits, misses = line.split()
                    if name.rsplit("/", 1)[-1] in probes:
                        print(name.rsplit("/", 1)[-1], hits, misses, sep="\t", file=stream)
        with metadata.open("a") as stream:
            print(f"clocksource_end={source.read_text().strip()}", file=stream)
        if re.search(r"^(?:overrun|commit overrun|dropped events):\s*[1-9]", stats, re.M):
            raise RuntimeError("lost ftrace records")
    finally:
        (instance / "tracing_on").write_text("0")
        instance.rmdir()
        for event in reversed(added):
            append(registry, f"-:{group}/{event}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--stop-file", type=Path)
    parser.add_argument("--seconds", type=int, default=300, choices=range(1, 3601), metavar="1..3600")
    args = parser.parse_args()
    def terminate(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, terminate)
    trace(args.output, args.seconds, args.stop_file)
