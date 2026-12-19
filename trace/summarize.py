"""Reconstruct the reports and per-signal data directly from three measured cohorts."""

import argparse
from pathlib import Path
import subprocess
import sys


SCRIPTS = Path(__file__).resolve().parent


def capture(script, arguments, destination):
    data = subprocess.check_output([sys.executable, "-B", str(SCRIPTS / script), *map(str, arguments)])
    destination.write_bytes(data.replace(b"\r\n", b"\n"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, help="parent of trace, trace-witness, and trace-upstream")
    args = parser.parse_args()
    for cohort in ("trace", "trace-witness", "trace-upstream"):
        root = args.results / cohort
        for clock in ("kvm-clock", "hpet"):
            for repetition in (1, 2, 3):
                trial = root / clock / f"rep{repetition}"
                capture("parse-trace.py", [trial], trial / "stages.tsv")
        capture("analyze.py", [root, "--per-wake", root / "wakes.tsv"], root / "report.md")
        if cohort != "trace":
            capture("shared-report.py", [root, "--per-wake", root / "shared-wakes.tsv"],
                    root / "handler-entry.md")


if __name__ == "__main__":
    main()
