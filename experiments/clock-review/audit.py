"""Rebuild the clock review from raw captures without booting any guests."""
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path
from statistics import median

from qpc import bounds

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from lab import linux_report, latency_regression

HERE = ROOT / "results" / "clock-review"


def table(path):
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def interrupts(folder, stage):
    rows = (folder / f"interrupts-{stage}.txt").read_text().splitlines()
    record, = [r.split() for r in rows if r.lstrip().startswith("LOC:")]
    return sum(int(value) for value in record[1:] if value.isdecimal())


def capture(name):
    root = HERE / name
    data = linux_report.read_capture(root)
    summary = {}
    for variant in ("baseline", "custom"):
        trials = [t for t in data["trials"] if t["variant"] == variant]
        records = [r for t in trials for r in t["measurement"]["rows"]]
        failed = [r for r in records if r["verdict"] == "FAILED"]
        passed = [r for r in records if r["verdict"] == "OK"]
        both = sum(r["raw_lower_ns"] <= r["observed_ns"] <= r["raw_upper_ns"] for r in records)
        slow = [r for r in records if r["sampled_tick_us"] == [9167]]
        summary[variant] = dict(
            misses=len(failed), total=len(records), inside_bounds=both,
            confirmed=sum(r["external"] == "corroborated" for r in records),
            median_ms=median(r["observed_ns"] for r in records)/1e6,
            min_miss_lower_ms=min((r["raw_lower_ns"]/1e6 for r in failed), default=None),
            max_pass_upper_ms=max((r["raw_upper_ns"]/1e6 for r in passed), default=None),
            local_interrupts=[interrupts(root/t["directory"], "after") -
                              interrupts(root/t["directory"], "before") for t in trials],
            tick_9167_waits=len(slow), tick_9167_misses=sum(r["verdict"] == "FAILED" for r in slow),
            tick_9167_rate=median(r["host_mono_ms_per_raw_s"] for r in slow) if slow else None)
    tx = (root / "adjtimex.txt").read_text()
    readings = re.findall(r"frequency:\s*(-?\d+).*?\btick:\s*(\d+)", tx, re.S)
    summary["adjtimex"] = dict(samples=len(readings), tick_9167=sum(t == "9167" for _, t in readings),
                               most_common=Counter(readings).most_common(1))
    result = latency_regression.evaluate(data)
    pairs = [p for c in result["cases"] for p in c["pairs"]]
    clean = [p["delta_ns"] for p in pairs if not p["exclusions"]]
    summary.update(verdict=result["status"], cases=result["counts"], pairs=result["measurements"],
                   median_delta_ms=median(p["delta_ns"] for p in pairs)/1e6,
                   eligible_delta_ms=median(clean)/1e6 if clean else None)
    return summary


def windows():
    shared = table(ROOT / "results/trace-upstream/shared-wakes.tsv")
    groups = {}
    for clock in ("kvm-clock", "hpet"):
        for rep in ("1", "2", "3"):
            rows = [r for r in shared if r["clocksource"] == clock and r["rep"] == rep]
            if len(rows) != 5:
                raise ValueError("expected five periodic signals per boot")
            groups[f"{clock}-{rep}"] = dict(
                guest_late=sum(int(r["guest_handler_late_ns"]) >= 40_000_000 for r in rows),
                raw_late=sum(int(r["host_store_late_low_ns"]) >= 40_000_000 for r in rows),
                qpc_receipts_late=sum(int(r["qpc_receipt_late_ns"]) >= 40_000_000 for r in rows),
                qpc_max_ms=max(int(r["qpc_receipt_late_ns"]) for r in rows)/1e6)
    rows = table(HERE / "qpc.tsv")
    boot = (HERE / "original/capture-complete.txt").read_text().strip()
    if any(r["boot_id"] != boot for r in rows):
        raise ValueError("clock observer ran on a different host boot")
    return dict(periodic=groups, observer_samples=len(rows),
                observer_tick_range=[fn(int(r["tick_us"]) for r in rows) for fn in (min, max)],
                observer=bounds(rows[0], rows[-1]))


if __name__ == "__main__":
    report = {n: capture(n) for n in ("original", "delay", "full", "pm")}
    report["windows"] = windows()
    print(json.dumps(report, indent=2))
