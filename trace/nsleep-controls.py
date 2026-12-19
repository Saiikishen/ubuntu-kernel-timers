"""Compare two instrumented nanosleep guests differing only in the idle tick setting."""

import argparse
from collections import Counter
from pathlib import Path
import re

from analyze import ms, require, tsv


def local_interrupts(path):
    line = next(line for line in path.read_text().splitlines() if line.lstrip().startswith("LOC:"))
    match = re.match(r"\s*LOC:\s*((?:\d+\s+)+)", line)
    return sum(map(int, match[1].split()))


def load(path):
    manifest = dict(line.split("=", 1) for line in (path / "host-manifest.txt").read_text().splitlines())
    groups = tsv(path / "nsleep-clock-groups.tsv")
    relative = {r["clock"]: r for r in groups if r["mode"] == "relative" and int(r["length_ns"]) == 10**9}
    require(len(relative) == 6, "expected all six supported one-second relative groups")
    marks = tsv(path / "qemu-raw.tsv")
    start, end = int(marks[0]["before_ns"]), int(marks[-1]["after_ns"])
    require(marks[0]["marker"] == "P" and marks[-1]["marker"] == "D", "incomplete source clock")
    clock = [r for r in tsv(path / "host-clock-pairs.tsv") if start <= int(r["raw_before_ns"]) <= end]
    ticks = Counter(int(r["tick_us"]) for r in clock)
    rate = 1000 * (int(clock[-1]["mono_ns"]) - int(clock[0]["mono_ns"])) / (
        int(clock[-1]["raw_before_ns"]) - int(clock[0]["raw_before_ns"]))
    interrupts = local_interrupts(path / "interrupts-after.txt") - local_interrupts(path / "interrupts-before.txt")
    return manifest, relative, interrupts, (end - start) / 1e9, rate, ticks


def report(root):
    default, periodic = [load(root / name) for name in ("default", "periodic")]
    for key in ("kernel_sha256", "initramfs_sha256", "qemu_sha256", "shim_sha256", "settings", "workload"):
        require(default[0][key] == periodic[0][key], f"control input mismatch: {key}")
    require(default[0]["cmdline"] + " nohz=off" == periodic[0]["cmdline"], "unexpected boot parameter change")
    lines = ["# Idle tick control", "", "Both boots used the same stock kernel, image, test executable "
             "and QEMU settings. The only change in the boot command was `nohz=off`. Neither arm "
             "enabled guest or KVM event tracing. Both recorded each nanosleep on the same host clock.", "",
             "| Guest clock | Default relative mean excess (ms) | Periodic relative mean excess (ms) | "
             "Default clock verdict | Periodic clock verdict |", "|---|---:|---:|---|---|"]
    for name, a in default[1].items():
        b = periodic[1][name]
        lines.append(f"| {name} | {ms(int(a['upstream_mean_late_ns']))} | {ms(int(b['upstream_mean_late_ns']))} "
                     f"| {a['upstream_clock_verdict']} | {b['upstream_clock_verdict']} |")
    lines.extend(["", "Each mean covers the ten relative one-second calls. The clock verdict also covers "
                  "the absolute cases reached by the original test.", "",
                  "| Guest idle tick | Local timer IRQs on both vCPUs | Test duration (RAW s) | "
                  "Local timer IRQs/s | WSL MONO ms per RAW s | Samples at 9,167 µs / all tick samples |",
                  "|---|---:|---:|---:|---:|---:|"])
    for label, (_, _, irqs, seconds, rate, counts) in zip(("Default", "Periodic"), (default, periodic)):
        lines.append(f"| {label} | {irqs:,} | {seconds:.2f} | {irqs/seconds:.1f} | "
                     f"{rate:.3f} | {counts[9167]} / {sum(counts.values())} |")
    lines.extend(["", "A clock that fails the relative group skips the same-length absolute group, so total "
                  "run durations can differ. IRQ rates use the port-bracketed test duration. "
                  "These are separate boots under naturally varying host clock settings.", ""])
    (root / "report.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("controls_root", type=Path)
    report(parser.parse_args().controls_root)
