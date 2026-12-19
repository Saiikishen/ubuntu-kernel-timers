"""Summarize a complete matrix of focused Ubuntu timer selftest boots."""

import argparse
import csv
import re
import shlex
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import median

from compare import RESULT, collect, field, host_manifest


TESTS = ("nsleep-lat", "set-timer-lat")
VARIANTS = ("baseline", "custom")
PRIMARY = ("CLOCK_MONOTONIC", "RELTIME", "PERIODIC")
SLEEP_RESULT = re.compile(
    r"^# (?:# Large (rel|abs) latency:\s*(\d+) ns :)?"
    r"(not ok|ok) (\d+) (?:# (SKIP) )?(CLOCK_[A-Z_]+)\s*$"
)
SIGNAL_RESULT = re.compile(
    r"^# (CLOCK_[A-Z_]+)\s+(ABSTIME|RELTIME) (PERIODIC|ONE-SHOT)"
    r" max latency:\s*(\d+) ns : \[(OK|FAILED)\]"
)
UNSUPPORTED = re.compile(r"^# (CLOCK_[A-Z_]+)\s+(ABSTIME|RELTIME) .*?\[UNSUPPORTED\]")


@dataclass
class Boot:
    accel: str
    rep: int
    variant: str
    path: Path
    manifest: dict
    release: str
    clocksource: str
    statuses: dict
    clocks: list
    primary_ms: float | None
    telemetry: dict
    steal: str


def clock_records(log, statuses):
    """Preserve explicit measurements and distinguish missing values from zero."""
    result = []
    active = None
    sleep_plan = None
    sleep_numbers = set()
    signal_keys = set()
    for line in log.splitlines():
        if line.startswith("# selftests: timers: "):
            active = line.split()[-1]
        if active == TESTS[0]:
            if match := re.fullmatch(r"# 1\.\.(\d+)", line):
                sleep_plan = int(match[1])
            if match := SLEEP_RESULT.fullmatch(line):
                mode, ns, outcome, number, skip, clock = match.groups()
                if int(number) in sleep_numbers:
                    raise ValueError(f"duplicate nanosleep subtest {number}")
                sleep_numbers.add(int(number))
                status = "SKIP" if skip else ("PASS" if outcome == "ok" else "FAIL")
                result.append((active, clock, mode or "", "", status, ns or ""))
        elif active == TESTS[1]:
            if match := SIGNAL_RESULT.match(line):
                clock, mode, interval, ns, verdict = match.groups()
                key = (clock, mode, interval)
                if key in signal_keys:
                    raise ValueError(f"duplicate timer measurement {key}")
                signal_keys.add(key)
                result.append((active, *key, "PASS" if verdict == "OK" else "FAIL", ns))
            elif match := UNSUPPORTED.match(line):
                # Upstream omits PERIODIC/ONE-SHOT in its unsupported diagnostic.
                result.append((active, *match.groups(), "", "UNSUPPORTED", ""))
    if statuses[TESTS[0]] in ("PASS", "FAIL") and (
        not sleep_plan or sleep_numbers != set(range(1, sleep_plan + 1))
    ):
        raise ValueError("nsleep-lat has incomplete clock results; inspect the TAP capture")
    return result


def phase_counters(path):
    """Count Linux vCPU thread CPU/wait deltas with both ends in the test phase."""
    summary = defaultdict(lambda: [0, 0, 0, False])
    previous = {}
    if not path.exists():
        return summary
    with path.open(encoding="utf-8", newline="") as src:
        for row in csv.DictReader(src, delimiter="\t"):
            tid, phase = row["tid"], row["phase"]
            old = previous.get(tid)
            previous[tid] = row
            if (phase not in TESTS or not old or old["phase"] != phase or
                    row["status"] != "observed" or old["status"] != "observed"):
                continue
            diffs = [int(row[k]) - int(old[k]) for k in ("mono_ns", "runtime_ns", "wait_ns")]
            if min(diffs) < 0 or diffs[0] == 0:
                continue
            for i, delta in enumerate(diffs):
                summary[phase][i] += delta
            if diffs[2] > 0 or (row["sched_schedstats"] == old["sched_schedstats"] == "1"):
                summary[phase][3] = True
    return summary


def guest_steal(path):
    """Linux's aggregate CPU times are in ticks; guest time overlaps user time."""
    counters = []
    for filename in ("guest-stat-before.txt", "guest-stat-after.txt"):
        if not (path / filename).is_file():
            return "unavailable"
        line = field(path, filename).splitlines()[0].split()
        if len(line) < 9 or line[0] != "cpu":
            return "unavailable"
        counters.append([int(value) for value in line[1:9]])
    deltas = [after - before for before, after in zip(*counters)]
    if min(deltas) < 0 or not sum(deltas):
        return "unavailable"
    return f"{100 * deltas[7] / sum(deltas):.2f}% ({deltas[7]} ticks)"


def monotonic_periodic_ms(rows):
    return next((int(ns) / 1e6 for test, clock, mode, interval, _, ns in rows
                 if test == TESTS[1] and (clock, mode, interval) == PRIMARY), None)


def read_boot(accel, rep, variant, path):
    info = host_manifest(path, variant)
    settings = shlex.split(info["settings"])
    if "-accel" not in settings or settings[settings.index("-accel") + 1].split(",")[0] != accel:
        raise ValueError(f"{path}: accelerator differs from directory name")
    observed = collect(path)
    if set(observed) != set(TESTS):
        raise ValueError(f"{path}: expected the two focused tests, found {list(observed)}")
    rows = clock_records(field(path, "timers.tap"), observed)
    return Boot(accel, rep, variant, path, info, field(path, "kernel-release.txt"),
                field(path, "clocksource.txt"), observed, rows, monotonic_periodic_ms(rows),
                phase_counters(path / "wsl-schedstat.tsv"), guest_steal(path))


def read_matrix(root, accelerators, repetitions):
    boots = []
    for accel in accelerators:
        by_rep = {}
        for path in (root / accel).iterdir():
            if path.is_dir() and (match := re.fullmatch(r"rep(\d+)", path.name)):
                rep = int(match[1])
                if rep in by_rep:
                    raise ValueError(f"duplicate repetition {rep} under {accel}")
                by_rep[rep] = path
        if set(by_rep) != set(range(1, repetitions + 1)):
            raise ValueError(f"{accel}: expected repetitions 1 through {repetitions}, found {sorted(by_rep)}")
        for rep, path in sorted(by_rep.items()):
            for variant in VARIANTS:
                boots.append(read_boot(accel, rep, variant, path / variant))
    return boots


def consistent(items, key, description):
    if len({key(item) for item in items}) != 1:
        raise ValueError(f"matrix mismatch: {description}")


def check_inputs(boots, accelerators):
    for filename in ("selftest-source.txt", "test-list.txt", "test-files.sha256", "kernel-cmdline.txt"):
        consistent(boots, lambda b: field(b.path, filename), filename)
    if len({field(b.path, "boot-id.txt") for b in boots}) != len(boots):
        raise ValueError("more than one capture used the same boot ID")
    for key in ("qemu_sha256", "qemu_version", "initramfs_sha256"):
        consistent(boots, lambda b: b.manifest[key], key)
    for variant in VARIANTS:
        group = [b for b in boots if b.variant == variant]
        consistent(group, lambda b: b.manifest["kernel_sha256"], f"{variant} kernel image")
        consistent(group, lambda b: b.release, f"{variant} guest release")
    if len({b.manifest["kernel_sha256"] for b in boots}) != 2 or len({b.release for b in boots}) != 2:
        raise ValueError("expected distinct kernel images and release names")
    for accel in accelerators:
        consistent([b for b in boots if b.accel == accel], lambda b: b.manifest["settings"],
                   f"machine settings within {accel}")
    def common_settings(boot):
        options = shlex.split(boot.manifest["settings"])
        options[options.index("-accel") + 1] = "<accelerator>"
        return tuple(options)

    consistent(boots, common_settings, "cross-accelerator QEMU settings other than -accel")


def write_clocks(path, boots):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(("accelerator", "rep", "kernel", "program", "clock", "mode", "interval",
                         "outcome", "latency_ns"))
        for b in boots:
            for row in b.clocks:
                writer.writerow((b.accel, b.rep, b.variant, *row))


def spread(values):
    if not values:
        return "unavailable"
    return f"{median(values):.2f} [{min(values):.2f}, {max(values):.2f}]"


def wait_pct(boot, phase):
    observed, _, wait, accounting = boot.telemetry.get(phase, (0, 0, 0, False))
    if observed == 0:
        return "unavailable"
    if not accounting:
        return "unverified"
    percent = 100 * wait / observed
    if 0 < percent < 0.001:
        return "<0.001%"
    return f"{percent:.3f}%"


def direct_reference(path, guest):
    if not path.exists():
        return ""
    if not (path / "runner-exit.txt").is_file():
        raise ValueError(f"{path}: incomplete direct WSL reference")
    manifest = {}
    for directory in (guest.path, path):
        manifest[directory] = dict(
            (name, digest) for digest, name in
            (line.split(maxsplit=1) for line in field(directory, "test-files.sha256").splitlines())
        )
    for name in TESTS:
        filename = f"timers/{name}"
        digest = manifest[path].get(filename, "")
        if not re.fullmatch("[0-9a-f]{64}", digest) or manifest[guest.path].get(filename) != digest:
            raise ValueError(f"{path}: {name} differs from guest binary")
    tap = field(path, "timers.tap")
    if re.findall(r"^1\.\.(\d+)\s*$", tap, re.MULTILINE) != ["2"]:
        raise ValueError(f"{path}: invalid direct WSL TAP plan")
    statuses = {}
    for line in tap.splitlines():
        if match := RESULT.match(line):
            outcome, number, name, directive = match.groups()
            if (name not in TESTS or name in statuses or int(number) != TESTS.index(name) + 1
                    or (directive and not directive.startswith("exit="))):
                raise ValueError(f"{path}: unexpected direct WSL test result {line}")
            statuses[name] = "PASS" if outcome == "ok" else "FAIL"
    if set(statuses) != set(TESTS):
        raise ValueError(f"{path}: direct WSL results are incomplete")
    primary = monotonic_periodic_ms(clock_records(tap, statuses))
    value = "unavailable" if primary is None else f"{primary:.2f} ms"
    return (
        "\n### Direct WSL reference\n\n"
        f"One run outside QEMU used WSL kernel `{field(path, 'kernel-release.txt')}` "
        f"and clocksource `{field(path, 'clocksource.txt')}`. The two test executables "
        f"matched the guest binaries by SHA-256. The reference recorded **{statuses[TESTS[0]]}** "
        f"for `nsleep-lat`, **{statuses[TESTS[1]]}** for `set-timer-lat`, and **{value}** "
        "for the same relative periodic monotonic timer maximum.\n\n"
        "This ordinary-user run has different permissions, CPU availability, and a different "
        "kernel from the root-run Ubuntu guests. Alarm-clock support may differ. "
        "This single reference gives context for the parent environment and is excluded "
        "from the matched comparisons.\n"
    )


def clocksource_control_rows(path, requested, kvm_runs, used):
    boot_arg = f" clocksource={requested}"
    for variant in VARIANTS:
        group = [b for b in kvm_runs if b.variant == variant]
        default = group[0]
        trial = read_boot("kvm", 1, variant, path / variant)
        for key in ("qemu_sha256", "qemu_version", "initramfs_sha256", "kernel_sha256"):
            if default.manifest[key] != trial.manifest[key]:
                raise ValueError(f"{trial.path}: clocksource control differs in {key}")
        for filename in ("kernel-release.txt", "selftest-source.txt", "test-list.txt", "test-files.sha256"):
            if field(default.path, filename) != field(trial.path, filename):
                raise ValueError(f"{trial.path}: clocksource control differs in {filename}")
        expected = shlex.split(default.manifest["settings"])
        expected[expected.index("-append") + 1] += boot_arg
        guest_cmdline = field(default.path, "kernel-cmdline.txt") + boot_arg
        if (shlex.split(trial.manifest["settings"]) != expected
                or field(trial.path, "kernel-cmdline.txt") != guest_cmdline):
            raise ValueError(f"{trial.path}: expected only clocksource={requested} to change")
        boot_id = field(trial.path, "boot-id.txt")
        if boot_id in used:
            raise ValueError(f"{trial.path}: clocksource control reused an existing boot ID")
        used.add(boot_id)
        defaults = ", ".join(sorted({b.clocksource for b in group}))
        selected = "yes" if trial.clocksource == requested else "no"
        value = "unavailable" if trial.primary_ms is None else f"{trial.primary_ms:.2f}"
        yield (f"| {variant} | {defaults} | {requested} | {trial.clocksource} | {selected} | "
               f"{trial.statuses[TESTS[0]]} | {trial.statuses[TESTS[1]]} | {value} |")


def clocksource_controls(root, boots):
    kvm_runs = [b for b in boots if b.accel == "kvm"]
    used = {field(b.path, "boot-id.txt") for b in boots}
    rows = []
    for requested in ("tsc", "hpet"):
        path = root / f"kvm-{requested}"
        if kvm_runs and path.exists():
            rows.extend(clocksource_control_rows(path, requested, kvm_runs, used))
    if not rows:
        return ""
    return "\n".join([
        "", "### KVM clocksource controls", "",
        "Each row is a separate boot that requested one guest clocksource with the same KVM "
        "settings, kernel image, initramfs and test binaries as its default KVM runs. "
        "The guest recorded the selected clocksource immediately before the tests. "
        "The metric is the same monotonic relative periodic timer maximum.", "",
        "| Kernel | Default KVM clocksources | Requested | Observed | Request selected? | "
        "nsleep-lat | set-timer-lat | Timer max, ms |",
        "|---|---|---|---|---|---|---|---:|", *rows, "",
        "A fallback leaves the requested intervention unconfirmed. These single-boot "
        "observations are separate from the repeated matrix.", ""
    ])


def report(boots, accelerators, repetitions, reference, controls):
    print("# Repeated timer tests\n")
    print(f"{len(boots)} independent boots, with {repetitions} repetitions per kernel and accelerator. "
          "Each boot ran the same two upstream binaries.\n")
    print("The latency metric is the maximum signal delivery lateness reported by "
          "`set-timer-lat` for relative periodic `CLOCK_MONOTONIC` timers, in milliseconds. "
          "Each boot contributes one maximum. Ranges describe the observed boots.\n")
    print("| Accelerator | Kernel | nsleep-lat failures | set-timer-lat failures | Median [min, max], ms |")
    print("|---|---|---:|---:|---:|")
    for accel in accelerators:
        for variant in VARIANTS:
            group = [b for b in boots if b.accel == accel and b.variant == variant]
            failures = [sum(b.statuses[test] == "FAIL" for b in group) for test in TESTS]
            values = [b.primary_ms for b in group if b.primary_ms is not None]
            print(f"| {accel} | {variant} | {failures[0]}/{len(group)} | {failures[1]}/{len(group)} | "
                  f"{spread(values)} (n={len(values)}) |")
    print("\n### Per-boot evidence\n")
    print("| Accelerator | Rep | Kernel | Clocksource | nsleep-lat | set-timer-lat | "
          "Timer max, ms | vCPU wait, nsleep-lat | vCPU wait, set-timer-lat | "
          "Guest steal, both programs |")
    print("|---|---:|---|---|---|---|---:|---:|---:|---:|")
    for b in boots:
        measurement = "unavailable" if b.primary_ms is None else f"{b.primary_ms:.2f}"
        print(f"| {b.accel} | {b.rep} | {b.variant} | `{b.clocksource}` | "
              f"{b.statuses[TESTS[0]]} | {b.statuses[TESTS[1]]} | {measurement} | "
              f"{wait_pct(b, TESTS[0])} | {wait_pct(b, TESTS[1])} | {b.steal} |")
    print("\nHost wait is Linux scheduler run-queue wait divided by observed vCPU-thread "
          "wall time, summed across interval pairs wholly inside a test phase. It covers "
          "runnable QEMU vCPUs waiting in WSL. Windows and Hyper-V scheduling remain outside "
          "this counter. A phase average cannot identify the cause of an individual wakeup. "
          "Unverified means no wait increment was seen and scheduler accounting was off or unknown. "
          "The last column shows the guest's `/proc/stat` steal ticks as a fraction of total CPU "
          "ticks across both tests; zero can also mean steal accounting was unavailable.\n")
    print("### Within-repetition differences\n")
    print("| Comparison | Median [min, max] difference, ms | Complete pairs |")
    print("|---|---:|---:|")
    index = {(b.accel, b.variant, b.rep): b for b in boots}
    comparisons = [((a, "custom"), (a, "baseline")) for a in accelerators]
    if len(accelerators) == 2:
        comparisons.extend(((accelerators[1], v), (accelerators[0], v)) for v in VARIANTS)
    for left, right in comparisons:
        deltas = []
        for r in range(1, repetitions + 1):
            a, b = index[(*left, r)].primary_ms, index[(*right, r)].primary_ms
            if a is not None and b is not None:
                deltas.append(a - b)
        print(f"| {' '.join(left)} minus {' '.join(right)} | {spread(deltas)} | {len(deltas)} |")
    if reference:
        print(reference)
    if controls:
        print(controls)
    print("\n### Configuration and scope\n")
    for variant in VARIANTS:
        b = next(b for b in boots if b.variant == variant)
        print(f"- {variant} used `{b.release}` (kernel SHA-256 `{b.manifest['kernel_sha256']}`).")
    for accel in accelerators:
        b = next(b for b in boots if b.accel == accel)
        print(f"- {accel} used `{b.manifest['settings']}`.")
        sources = sorted({item.clocksource for item in boots if item.accel == accel})
        print(f"- Observed {accel} guest clocksources were {', '.join(sources)}.")
    print("\nThe same-accelerator kernel contrast changes several kernel build settings together. "
          "WSL and the physical host are shared across all trials. Accelerator changes "
          "can also affect the guest clocksource and CPU features. These comparisons "
          "measure sensitivity to the tested combinations.\n")
    print("For per-clock diagnostics use `--clocks-tsv`. The nanosleep test prints a ten-sleep "
          "average excess only when it breaches the 40 ms bound. Blank values on passed or "
          "skipped clock checks have no exact reported measurement. The signal timer "
          "rows record explicit maxima for each measured clock and mode; remaining checks "
          "for early delivery and counts are preserved in each boot's `timers.tap`.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--accelerators", nargs="+", choices=("kvm", "tcg"), default=["kvm", "tcg"])
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--clocks-tsv", type=Path)
    args = parser.parse_args()
    if args.repetitions < 1 or len(set(args.accelerators)) != len(args.accelerators):
        parser.error("use positive repetitions and distinct accelerators")
    try:
        boots = read_matrix(args.root, args.accelerators, args.repetitions)
        check_inputs(boots, args.accelerators)
        reference = direct_reference(args.root / "wsl-reference", boots[0])
        controls = clocksource_controls(args.root, boots)
        if args.clocks_tsv:
            write_clocks(args.clocks_tsv, boots)
        report(boots, args.accelerators, args.repetitions, reference, controls)
    except (OSError, ValueError, KeyError, IndexError) as error:
        sys.exit(f"Cannot summarize runs: {error}")


if __name__ == "__main__":
    main()
