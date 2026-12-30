"""Use the same CLI and process exit codes as a CI job."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from lab import ROOT
import timerlab


WSL = ROOT / "results/linux-kvm/wsl-control"


class RegressionCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", ROOT / "timerlab.py", *args],
                                cwd=self.work, capture_output=True, encoding="utf-8", timeout=90)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout + result.stderr

    def test_recorded_guest_delay_and_clock_controls(self):
        # Real same-config kernel injection, real WSL clock slew and a
        # config control. Recompute from markers without trusting saved JSON.
        for name, code, status, eligible, failed in (
                ("delay", 1, "REGRESSION", 18, (0, 36)),
                ("original", 3, "INCONCLUSIVE", 1, (1, 31)),
                ("full", 0, "NO_REGRESSION", 33, (0, 0)),
                ("pm", 3, "INCONCLUSIVE", 32, (0, 0))):
            with self.subTest(name=name):
                src = ROOT / "results/clock-review" / name
                dest = self.work / name
                self.cli("regress", src, "--fail-on-regression", "--output", dest, expected=code)
                report = json.loads((dest / "report.json").read_text(encoding="utf-8"))
                self.assertEqual(report["status"], status)
                m = report["measurements"]
                self.assertEqual(m["eligible"], eligible)
                self.assertEqual((m["baseline_failed"], m["custom_failed"]), failed)
                if name == "delay":
                    self.assertEqual(report["counts"]["regression"], 7)
                    self.assertEqual(report["counts"]["inconclusive"], 5)
                    self.assertTrue(all(59e6 < c["median_delta_ns"] < 61e6 for c in report["cases"]))

    def test_suite_gate_flags_new_misses_and_fails_on_injected_regression(self):
        dest = self.work / "functional"
        self.cli("regress", "--fail-on-regression", "--output", dest, expected=3)
        summary = json.loads(self.cli("report", dest, "--json"))
        self.assertEqual(summary["status"], "INCONCLUSIVE")
        self.assertEqual(summary["program_status"], "NO_REGRESSION")
        self.assertEqual(len(summary["one_shot"]["newly_late"]), 11)
        self.assertEqual(summary["counts"]["unchanged"], 9)
        source = self.work / "copy"
        for name in ("baseline", "custom"):
            shutil.copytree(ROOT / "results/v1-comparison" / name, source / name)
        tap = source / "custom/timers.tap"
        tap.write_text(tap.read_text().replace("ok 5 selftests:", "not ok 5 selftests:"))
        flagged = self.work / "gate"
        self.cli("regress", source, "--fail-on-regression", "--output", flagged, expected=1)
        self.assertIn("| `mqueue-lat` | PASS | FAIL | regression |", self.cli("report", flagged))
        self.cli("regress", source, "--output", self.work / "diagnostic")
        self.cli("regress", source, "--delta-ms", "10", "--output", self.work / "invalid", expected=2)

    def test_linux_gate_recomputes_raw_inputs_and_distinguishes_insufficient_evidence(self):
        source = shutil.copytree(WSL, self.work / "raw run")
        (source / "report.json").write_text("stale")
        dest = self.work / "review"
        self.cli("regress", source, "--delta-ms", "6", "--fail-on-regression", "--output", dest, expected=3)
        result = json.loads(self.cli("report", dest, "--json"))
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertEqual(result["policy"]["delta_ms"], 6)
        self.assertEqual(result["measurements"]["newly_late"], 9)
        self.assertEqual((source / "report.json").read_text(), "stale")
        self.cli("regress", source, "--output", dest, expected=2)
        self.cli("regress", source, "--output", source / "recursive", expected=2)
        self.cli("regress", source, "--delta-ms", "0", "--output", self.work / "invalid", expected=2)
        manifest = source / "01-oneshot-custom/host-manifest.txt"
        manifest.write_text(manifest.read_text() + "\nvariant=custom\n")
        self.cli("regress", source, "--output", self.work / "broken", expected=2)

    def test_synthetic_three_ms_shift_reaches_the_cli_gate(self):
        # Borrow the archive layout, but synthesize every one-shot measurement
        # in a temporary copy. This exercises the readers, not a live kernel.
        source = shutil.copytree(ROOT / "results/regression/periodic", self.work / "synthetic",
                                 ignore=shutil.ignore_patterns("report.*", "regression", "serial.log",
                                                               "host-clock-pairs.tsv", "qemu-raw.tsv", "port.bin"))
        sec = 1_000_000_000
        for guest in source.glob("*-oneshot-*"):
            base = 100 * sec * int(guest.name[:2])
            delays = [2_300_000] * 12
            if guest.name.endswith("-custom"):
                delays[0] += 3_000_000
            tap = guest / "timers.tap"
            sequence = iter(delays)
            edited, count = re.subn(r"ONE-SHOT max latency:\s+\d+ ns : \[OK\]",
                                    lambda _: f"ONE-SHOT max latency: {next(sequence)} ns : [OK]", tap.read_text())
            self.assertEqual(count, 12)
            tap.write_text(edited)
            markers = [("P", base)]
            for i, ns in enumerate(delays):
                start = base + (1 + 2*i) * sec
                end = start + sec + ns
                markers.extend([("S", start - 10_000), ("s", start + 10_000),
                                ("e", end - 10_000), ("E", end + 10_000)])
            markers.append(("D", base + 25 * sec))
            (guest / "port.bin").write_bytes("".join(m for m, _ in markers).encode())
            (guest / "qemu-raw.tsv").write_text("marker\tbefore_ns\tafter_ns\n" + "".join(
                f"{m}\t{t}\t{t+100}\n" for m, t in markers))
            (guest / "host-clock-pairs.tsv").write_text("raw_before_ns\tmono_ns\traw_after_ns\n" + "".join(
                f"{t}\t{t}\t{t}\n" for t in range(base - sec, base + 27 * sec, sec // 100)))
        dest = self.work / "detected"
        self.cli("regress", source, "--fail-on-regression", "--output", dest, expected=1)
        result = json.loads((dest / "report.json").read_text())
        self.assertEqual(result["status"], "REGRESSION")
        self.assertEqual(result["measurements"]["eligible"], 36)
        self.assertEqual(result["counts"]["regression"], 1)
        self.assertEqual(result["cases"][0]["median_delta_ns"], 3_000_000)
        self.cli("regress", source, "--delta-ms", "10", "--fail-on-regression", "--output", self.work / "old")

    def test_analysis_emits_both_verdicts_and_rejects_single_guest(self):
        dest = self.work / "analysis"
        self.cli("analyze", WSL, "--output", dest, "--fail-on-regression", expected=3)
        primary = json.loads(self.cli("report", dest, "--json"))
        self.assertEqual(primary["status"], "FAIL")
        self.assertEqual(primary["regression"]["status"], "INCONCLUSIVE")
        self.assertEqual(primary["regression"]["report"], "regression/report.json")
        self.assertIn("Too few rounds", self.cli("report", dest / "regression"))
        self.cli("regress", ROOT / "results/linux-kvm/ubuntu-sleep", "--output", self.work / "single", expected=2)
        self.cli("run", "--host", "linux", "--fail-on-regression", expected=2)
        self.cli("run", "--compare", "--fail-on-test", "--fail-on-regression", expected=2)

    def test_live_gate_defaults_to_three_rounds_without_booting_a_vm(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder, patch.object(
            timerlab.linux_host, "capture", side_effect=RuntimeError("mock capture")
        ) as launch, patch.object(sys, "argv", [
            "timerlab.py", "run", "--host", "linux", "--compare", "--fail-on-regression",
            "--output", str(Path(folder) / "out")
        ]), redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "mock capture"):
            timerlab.main()
        self.assertEqual(launch.call_args.args[0].repeat, 3)
