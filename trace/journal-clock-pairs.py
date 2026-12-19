"""Recover the journal's entry timestamps for one local Linux boot, without message contents."""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import uuid


def collect(boot_id, destination, resolved_clock_changes):
    boot = uuid.UUID(boot_id).hex
    command = ["journalctl", "-b", boot, "-o", "json", "--no-pager",
               "--output-fields=__REALTIME_TIMESTAMP,__MONOTONIC_TIMESTAMP,_BOOT_ID"]
    if resolved_clock_changes:
        command += ["-u", "systemd-resolved.service", "--grep", "^Clock change detected[.] Flushing caches[.]$"]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    pairs = []
    for raw in result.stdout.splitlines():
        entry = json.loads(raw)
        if entry["_BOOT_ID"] != boot:
            raise ValueError("unexpected boot in journal")
        pairs.append((int(entry["__MONOTONIC_TIMESTAMP"]), int(entry["__REALTIME_TIMESTAMP"])))
    if not pairs:
        raise ValueError("no matching journal clock pairs")
    pairs.sort()
    with destination.open("x", newline="") as stream:
        stream.write(f"# boot_id={uuid.UUID(boot)}\n")
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(("journal_monotonic_us", "journal_realtime_us"))
        writer.writerows(pairs)
    print(f"Saved {len(pairs)} entry timestamp pairs")


def summarize(source, destination):
    with source.open() as stream:
        boot = stream.readline().strip()
        reader = csv.DictReader(stream, delimiter="\t")
        rows = [(int(r["journal_monotonic_us"]), int(r["journal_realtime_us"])) for r in reader]
    with destination.open("w", newline="") as stream:
        stream.write(boot + "\n")
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(("start_mono_us", "end_mono_us", "start_utc", "end_utc",
                         "net_change_real_minus_mono_us"))
        for (m1, r1), (m2, r2) in zip(rows, rows[1:]):
            change = (r2 - r1) - (m2 - m1)
            if abs(change) > 50_000:
                utc1 = datetime.fromtimestamp(r1 / 1e6, timezone.utc)
                utc2 = datetime.fromtimestamp(r2 / 1e6, timezone.utc)
                writer.writerow((m1, m2, utc1.isoformat(), utc2.isoformat(), change))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_subparsers(dest="action", required=True)
    extract = action.add_parser("collect", help="extract reception timestamps from the journal")
    extract.add_argument("boot_id")
    extract.add_argument("output", type=Path)
    extract.add_argument("--resolved-clock-changes", action="store_true",
                         help="include only systemd-resolved's clock-change notifications")
    report = action.add_parser("summarize", help="list adjacent intervals with more than 50 ms net change")
    report.add_argument("input", type=Path)
    report.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "collect":
        collect(args.boot_id, args.output, args.resolved_clock_changes)
    else:
        summarize(args.input, args.output)
