"""TimerLab command-line support. The existing capture scripts remain usable directly."""
import csv
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
VERSION = "1.1.0.dev0"
BOUND_NS = 40_000_000


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def execute(script, *arguments, save_stdout=None):
    command = [sys.executable, "-B", "-X", "utf8", str(ROOT / script), *map(str, arguments)]
    result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode:
        detail = result.stdout.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"{script} failed ({result.returncode})\n{detail[-2000:]}")
    if save_stdout:
        save_stdout.write_bytes(result.stdout.replace(b"\r\n", b"\n"))
