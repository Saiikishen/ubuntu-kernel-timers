#!/usr/bin/env python3
"""Reproduce the timer experiments or record an instrumented QEMU boot."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import secrets
import subprocess
import sys

from lab import ROOT, VERSION
from lab import analysis, live


def parser():
    cli = argparse.ArgumentParser(description=__doc__ + " Default: replay the bundled traces.")
    cli.add_argument("--version", action="version", version="TimerLab " + VERSION)
    commands = cli.add_subparsers(dest="action")
    replay = commands.add_parser("replay", help="recompute the published results offline")
    replay.add_argument("--full", action="store_true", help="also rebuild repeat, signal, delivery, control and Windows tables")
    doctor = commands.add_parser("doctor", help="check prerequisites for a live run")
    doctor.add_argument("--offline", action="store_true", help="check the bundled inputs only")
    run = commands.add_parser("run", help="trace nsleep-lat on a prepared Windows + WSL2 host")
    analyze = commands.add_parser("analyze", help="recompute a saved run or one nsleep trial")
    analyze.add_argument("directory", type=Path)
    report = commands.add_parser("report", help="print a saved report")
    report.add_argument("directory", type=Path)
    report.add_argument("--json", action="store_true")
    for command in (run, doctor):
        command.add_argument("--minimal", action="store_true", help="skip external WSL clock monitors")
        command.add_argument("--compare", action="store_true", help="also include stock and custom timer suite boots")
        command.add_argument("--custom-kernel", help="absolute Linux path to the second kernel image for --compare")
        command.add_argument("--distro", help="WSL distribution (default: WSL default)")
        command.add_argument("--linux-user", help="non-root WSL user (default: distribution login)")
        command.add_argument("--lab-dir", help="absolute Linux path to prepared images")
        command.add_argument("--qemu-bin", help="absolute Linux path to QEMU")
    for command in (replay, run, analyze):
        command.add_argument("--output", type=Path, help="new directory (default: runs/<unique ID>)")
        command.add_argument("--fail-on-test", action="store_true", help="exit 1 for a diagnosed nsleep-lat failure")
    return cli


def main():
    cli = parser()
    args = cli.parse_args(sys.argv[1:] or ["replay"])
    if args.action in ("run", "doctor") and args.custom_kernel is not None:
        if not args.compare or getattr(args, "offline", False):
            cli.error("--custom-kernel requires a live --compare")
        if not args.custom_kernel.startswith("/"):
            cli.error("--custom-kernel requires an absolute Linux path")
    if args.action == "report":
        path = args.directory / ("report.json" if args.json else "report.md")
        print(path.read_text(encoding="utf-8"), end="")
        return 0
    if args.action == "doctor":
        if args.offline:
            analysis.check_archive()
            print("Bundled timer inputs found. Run 'replay' to verify the measurements.")
        else:
            live.preflight(args)
        return 0
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = (args.output or ROOT / "runs" / f"{args.action}-{stamp}-{secrets.token_hex(3)}").resolve()
    if out.is_relative_to(ROOT / "results"):
        cli.error("the published results are read-only inputs")
    if args.action == "run" and not out.is_relative_to(ROOT):
        cli.error("live output must be inside this checkout")
    if args.action == "analyze":
        source = args.directory.resolve(strict=True)
        if not source.is_dir() or out.is_relative_to(source):
            cli.error("choose a capture directory and a separate new output directory")
    out.mkdir(parents=True, exist_ok=False)
    print(f"Output: {out}", flush=True)
    if args.action == "run":
        live.capture(args, out)
    elif args.action == "replay":
        analysis.prepare_replay(out, args.full)
    else:
        analysis.import_run(source, out)
    failed = analysis.analyze(out, args.action)
    print((out / "report.md").read_text(encoding="utf-8"))
    print(f"Saved {out / 'report.md'} and report.json")
    return int(args.fail_on_test and failed)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f"TimerLab error: {exc}", file=sys.stderr)
        sys.exit(2)
    except KeyboardInterrupt:
        sys.exit(130)
