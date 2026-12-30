#!/usr/bin/env python3
"""Reproduce the timer experiments or record an instrumented QEMU boot."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import secrets
import subprocess
import sys

from lab import ROOT, VERSION
from lab import analysis, linux_host, linux_report, live, oneshot, regression, stress


INSTALLED = ROOT == Path("/usr/share/timerlab")


def runs_directory():
    """Keep packaged inputs read-only and new measurements in per-user state."""
    if not INSTALLED:
        return ROOT / "runs"
    state = Path(os.environ.get("XDG_STATE_HOME", ""))
    if not state.is_absolute():
        state = Path.home() / ".local/state"
    return state / "timerlab/runs"


def parser():
    cli = argparse.ArgumentParser(description=__doc__ + " Default: replay the bundled traces.")
    cli.add_argument("--version", action="version", version="TimerLab " + VERSION)
    commands = cli.add_subparsers(dest="action")
    replay = commands.add_parser("replay", help="recompute the published results offline")
    replay.add_argument("--full", action="store_true",
                        help="also rebuild repeat, signal, delivery, control, Windows and one-shot studies")
    shots = commands.add_parser("oneshot", help="analyze paired one-shot timers offline and build an interactive report")
    shots.add_argument("directory", type=Path, nargs="?", default=oneshot.ARCHIVE,
                       help="study root or individual pair (default: bundled one-shot study)")
    regress = commands.add_parser("regress", help="compare stock and custom kernel outcomes or repeated latency")
    regress.add_argument("directory", nargs="?", type=Path, default=ROOT / "results/v1-comparison",
                         help="paired raw capture directory (default: bundled nine-program comparison)")
    regress.add_argument("--delta-ms", type=int, help="positive latency change threshold in ms (Linux pairs, default 2)")
    doctor = commands.add_parser("doctor", help="check prerequisites for a live run")
    doctor.add_argument("--offline", action="store_true", help="check the bundled inputs only")
    run = commands.add_parser("run", help="measure timers on Linux/KVM or Windows + WSL2")
    load = commands.add_parser("stress", help="measure one-shot delays at idle and under guest load on Linux/KVM")
    load.add_argument("--check", action="store_true", help="verify stress prerequisites without booting guests")
    load.add_argument("--distro", help="WSL distribution when launched from Windows")
    load.add_argument("--profiles", nargs="+", choices=stress.PROFILES, default=list(stress.PROFILES),
                      help="guest workloads (default: cpu memory io). Every round also measures idle")
    load.set_defaults(workload="oneshot")
    analyze = commands.add_parser("analyze", help="recompute a saved run or one nsleep trial")
    analyze.add_argument("directory", type=Path)
    report = commands.add_parser("report", help="print a saved report")
    report.add_argument("directory", type=Path)
    report.add_argument("--json", action="store_true")
    for command in (run, doctor, load):
        if command is not load:
            command.add_argument("--minimal", action="store_true", help="skip external WSL clock monitors")
            command.add_argument("--host", choices=("linux", "wsl"),
                                 help="live backend (default: Linux on Linux, Windows/WSL on Windows)")
            command.add_argument("--workload", choices=("oneshot", "nsleep", "both"),
                                 help="Linux workload (default: both)")
            command.add_argument("--distro", help="WSL distribution (default: WSL default)")
            command.add_argument("--linux-user", help="non-root WSL user (default: distribution login)")
            command.add_argument("--shots-only", action="store_true", help="skip the periodic cases in the Linux one-shot probe")
            command.add_argument("--pair-nsleep", action="store_true",
                                 help="also run nsleep on a custom guest built with CONFIG_X86_IOPL_IOPERM=y")
            command.add_argument("--pin-cpus", metavar="A,B:C,D",
                                 help="Linux QEMU CPU sets, one per VM, swapped on even rounds")
        command.add_argument("--compare", action="store_true", help="include a second guest kernel")
        command.add_argument("--nohz-off", "--periodic", dest="periodic", action="store_true",
                             help="keep the guest idle tick running (nohz=off), independent of the workload")
        command.add_argument("--repeat", type=int, help="rounds per profile, 1 to 99 (default 4)" if command is load
                             else "Linux repetitions per workload, 1 to 99")
        command.add_argument("--machine", help="Linux QEMU machine (default: pc-i440fx-10.0 if present, else pc)")
        command.add_argument("--allow-wsl", action="store_true", help="permit a labeled WSL control on the Linux backend")
        command.add_argument("--custom-kernel", help="absolute Linux path to the second kernel image for --compare")
        command.add_argument("--lab-dir", help="absolute Linux path to prepared images")
        command.add_argument("--qemu-bin", help="absolute Linux path to QEMU")
    for command in (replay, run, analyze, shots, regress, load):
        location = "per-user TimerLab state" if INSTALLED else "runs/<unique ID>"
        command.add_argument("--output", type=Path, help=f"new directory (default: {location})")
        gate = command.add_mutually_exclusive_group()
        if command is not regress:
            gate.add_argument("--fail-on-test", action="store_true",
                              help="exit 1 if an included one-shot check fails" if command is shots
                              else "exit 1 for a failed primary measurement")
        if command not in (shots, load):
            gate.add_argument("--fail-on-regression", action="store_true",
                              help="require a pair and exit 1 on regression or 3 on inconclusive evidence")
    cli.set_defaults(fail_on_test=False, fail_on_regression=False)
    return cli


def main():
    cli = parser()
    args = cli.parse_args(sys.argv[1:] or ["replay"])
    if args.action == "run" and args.fail_on_regression and not args.compare:
        cli.error("--fail-on-regression requires run --compare")
    if args.action in ("run", "doctor", "stress") and args.custom_kernel is not None:
        if not args.compare or getattr(args, "offline", False):
            cli.error("--custom-kernel requires a live --compare")
        if not args.custom_kernel.startswith("/"):
            cli.error("--custom-kernel requires an absolute Linux path")
    linux = False
    if args.action == "stress":
        if len(args.profiles) != len(set(args.profiles)):
            cli.error("choose each stress profile once")
        if args.repeat is None:
            args.repeat = 4
        if not 1 <= args.repeat <= 99:
            cli.error("--repeat requires an integer from 1 to 99")
    if args.action in ("run", "doctor"):
        linux = (args.host or ("linux" if sys.platform == "linux" else "wsl")) == "linux"
        specific = (args.workload or args.periodic or args.repeat is not None or args.machine
                    or args.allow_wsl or args.shots_only or args.pin_cpus or args.pair_nsleep)
        if getattr(args, "offline", False) and (args.host or specific):
            cli.error("--offline does not check a live host")
        if linux and (args.distro or args.linux_user or args.minimal):
            cli.error("--distro, --linux-user and --minimal require the Windows/WSL backend")
        if not linux and specific:
            cli.error("Linux measurement options require --host linux")
        args.workload = args.workload or "both"
        if args.shots_only and args.workload != "oneshot":
            cli.error("--shots-only requires --workload oneshot")
        if args.pair_nsleep and (not args.compare or args.workload == "oneshot"):
            cli.error("--pair-nsleep requires --compare and a workload that includes nsleep")
        if linux and args.workload == "nsleep" and args.compare and not args.pair_nsleep:
            cli.error("use --pair-nsleep with a custom kernel that supports ioperm")
        if linux and args.workload == "nsleep" and args.fail_on_regression:
            cli.error("latency regression requires a one-shot comparison")
        if args.repeat is None:
            args.repeat = 3 if linux and args.fail_on_regression else 1
        if not 1 <= args.repeat <= 99:
            cli.error("--repeat requires an integer from 1 to 99")
    if args.action == "report":
        path = args.directory / ("report.json" if args.json else "report.md")
        print(path.read_text(encoding="utf-8"), end="")
        return 0
    if args.action == "doctor":
        if args.offline:
            analysis.check_archive()
            print("Bundled timer inputs found. Run 'replay' to verify the measurements.")
        elif linux:
            linux_host.preflight(args)
        else:
            live.preflight(args)
        return 0
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = (args.output or runs_directory() / f"{args.action}-{stamp}-{secrets.token_hex(3)}").resolve()
    if INSTALLED and out.is_relative_to(ROOT):
        cli.error("choose an output directory outside the installed package")
    if out.is_relative_to(ROOT / "results"):
        cli.error("the published results are read-only inputs")
    if args.action in ("run", "stress") and not INSTALLED and not out.is_relative_to(ROOT):
        cli.error("live output must be inside this checkout")
    if args.action == "stress":
        if sys.platform == "win32":
            return stress.from_windows(args, out)
        if args.distro:
            cli.error("--distro applies only when launching from Windows")
        if args.check:
            linux_host.preflight(args, stress=True)
            return 0
    if args.action in ("analyze", "oneshot", "regress"):
        source = args.directory.resolve(strict=True)
        if not source.is_dir() or out.is_relative_to(source):
            cli.error("choose a capture directory and a separate new output directory")
    stress_replay = args.action == "analyze" and (source / stress.PLAN).is_file()
    if stress_replay and args.fail_on_regression:
        cli.error("stress contrasts load with idle. Use --fail-on-test for missed deadlines")
    out.mkdir(parents=True, exist_ok=False)
    print(f"Output: {out}", flush=True)
    capture = None
    if args.action == "stress" or stress_replay:
        if stress_replay:
            stress.import_capture(source, out)
        else:
            stress.capture(args, out)
        failed = stress.analyze(out)["status"] == "FAIL"
    elif args.action == "regress":
        result = regression.evaluate(source, args.delta_ms)
        regression.write(out, result)
        verdict = result["status"]
        failed = False
    elif linux:
        linux_host.capture(args, out)
        capture = linux_report.analyze(out)
        failed = capture["status"] == "FAIL"
    elif args.action == "analyze" and (source / "linux-host.json").is_file():
        linux_report.import_capture(source, out)
        capture = linux_report.analyze(out)
        failed = capture["status"] == "FAIL"
    elif args.action == "oneshot":
        failed = oneshot.replay(source, out)["status"] == "FAIL"
    else:
        study = None
        if args.action == "run":
            live.capture(args, out)
        elif args.action == "replay":
            analysis.prepare_replay(out, args.full)
            if args.full:
                study = oneshot.ARCHIVE
        else:
            analysis.import_run(source, out)
            if (source / "oneshot").is_dir():
                study = source / "oneshot"
        related = None
        if study:
            print("Regenerating the separate one-shot study...", flush=True)
            (out / "oneshot").mkdir()
            related = oneshot.replay(study, out / "oneshot")
        failed = analysis.analyze(out, args.action, related)
    if args.action in ("run", "analyze", "replay") and not stress_replay:
        verdict = regression.attach(out, capture)
        if args.fail_on_regression and verdict is None:
            cli.error("--fail-on-regression requires a paired comparison")
    print((out / "report.md").read_text(encoding="utf-8"))
    print(f"Saved {out / 'report.md'} and report.json")
    explorer = (out if (out / "report.html").is_file() else out / "oneshot") / "report.html"
    if explorer.is_file():
        label = "timer delays under load" if args.action == "stress" or stress_replay else "one-shot timers"
        print(f"Explore {label}: {explorer}")
    if args.fail_on_regression:
        return {"NO_REGRESSION": 0, "REGRESSION": 1, "INCONCLUSIVE": 3}[verdict]
    if args.fail_on_test and capture and capture["status"] == "INCONCLUSIVE":
        return 3
    return int(args.fail_on_test and failed)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f"TimerLab error: {exc}", file=sys.stderr)
        sys.exit(2)
    except KeyboardInterrupt:
        sys.exit(130)
