"""Write a readable per-signal report from the validated host and guest traces."""

import argparse
import csv
import runpy
from pathlib import Path


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def scaled(value, divisor, digits):
    return f"{int(value) / divisor:.{digits}f}" if value not in ("", None) else "—"


def report(root, trials):
    lines = ["# Virtual timer delivery under kvm-clock", "",
             "Each row is a signal in the instrumented Ubuntu one-second periodic selftest. "
             "The application bounds come from its shared-memory store in WSL RAW time. "
             "The callback lateness comes from the guest's monotonic clock.", "",
             "| Boot | Signal | Guest callback late (ms) | Application late on host (ms) | "
             "Programmed interval, WSL MONO (ms) | Arm to firing, WSL RAW (ms) | "
             "WSL timer base past expiry (µs) | Runnable wait in late window (µs) | "
             "Guest IRQ to callback (µs) |",
             "|---|---:|---:|---|---:|---:|---:|---:|---:|"]
    for trial in trials:
        rows = read(trial / "delivery-wakes.tsv")
        if [int(row["index"]) for row in rows] != list(range(1, 6)):
            raise ValueError(f"expected the five ordered selftest signals in {trial}")
        for row in rows:
            prefix = "host_lapic_last_candidate_"
            unique = row["host_lapic_candidate_count"] == "1"
            def timer(field, divisor, digits):
                return scaled(row.get(prefix + field), divisor, digits) if unique else "—"
            lo = scaled(row["host_store_late_low_ns"], 1e6, 3)
            hi = scaled(row["host_store_late_high_ns"], 1e6, 3)
            cells = (trial.relative_to(root).as_posix(), row["index"],
                     scaled(row["guest_deadline_to_callback_ns"], 1e6, 3), f"{lo} to {hi}",
                     timer("host_programmed_mono_interval_ns", 1e6, 3),
                     scaled(row.get("host_lapic_observed_program_to_fire_raw_ns"), 1e6, 3) if unique else "—",
                     timer("base_late_ns", 1e3, 1),
                     scaled(row["vcpu_runnable_ns"], 1e3, 1),
                     scaled(row["guest_irq_entry_to_callback_ns"], 1e3, 1))
            lines.append("| " + " | ".join(cells) + " |")
    lines.extend(["", "The timer columns require a single host LAPIC expiry in the per-signal "
                  "search window. The RAW interval subtracts the observed host timer arm timestamp "
                  "from its expiry-entry timestamp. The MONOTONIC interval uses the saved host "
                  "timer deadline and a locally interpolated MONOTONIC arm time. The timer-base column uses the host "
                  "kernel's own expiry comparison. Runnable wait covers the conservative overlap "
                  "from the host deadline to estimated guest callback entry.", "",
                  "## Cross-check against Windows", "",
                  "Median milliseconds per Windows QPC second between paired markers across the "
                  "five-signal case. Ranges account for the calibration and local receive-queue "
                  "intervals. Windows forwarding time can vary.", "",
                  "| Boot | Marker pairs | WSL RAW | RAW range | WSL MONO | MONO range |",
                  "|---|---:|---:|---|---:|---|"])
    compare = runpy.run_path(str(Path(__file__).with_name("clock-domains.py")))["summarize"]
    for trial in trials:
        values = [trial.relative_to(root).as_posix(), *compare(trial)]
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("trials", nargs="+", type=Path, help="completed trial paths under root")
    args = parser.parse_args()
    (args.root / "report.md").write_text(report(args.root, args.trials), encoding="utf-8")
