"""Rebuild the recorded stress comparison and validate its guest evidence."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

from lab import ROOT, VERSION, linux_shot, stress


STUDY = ROOT / "results/stress"
INSTALLED = ROOT / "results/packaging/installed-smoke"


class RecordedStress(unittest.TestCase):
    def test_installed_package_recording(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            out = Path(folder)
            stress.import_capture(INSTALLED, out)
            rebuilt = stress.analyze(out)
            saved = json.loads((INSTALLED / "report.json").read_text(encoding="utf-8"))
            # Preserve the historical prerelease report. All guest values and
            # the upper bounds must still replay exactly. Its old "lower"
            # bounds used two outside markers and cannot be recovered.
            self.assertEqual(rebuilt["plan"], saved["plan"])
            for current, old in zip(rebuilt["trials"], saved["trials"], strict=True):
                self.assertEqual(current["boot_id"], old["boot_id"])
                self.assertEqual(current["inputs"], old["inputs"])
                self.assertEqual(current["load"], old["load"])
                new_rows, old_rows = current["measurement"]["rows"], old["measurement"]["rows"]
                for actual, original in zip(new_rows, old_rows, strict=True):
                    self.assertIsNone(actual["raw_lower_ns"])
                    for key, value in original.items():
                        if key != "raw_lower_ns":
                            self.assertEqual(actual[key], value, key)
            for current, old in zip(rebuilt["comparisons"], saved["comparisons"], strict=True):
                for actual, original in zip(current["pairs"], old["pairs"], strict=True):
                    self.assertEqual(actual["delta_ns"], original["delta_ns"])
                    self.assertIsNone(actual["raw_delta_low_ns"])
                    self.assertIsNone(actual["raw_delta_high_ns"])
                    self.assertFalse(actual["eligible"])
        self.assertEqual(rebuilt["status"], "PASS")
        self.assertEqual(len(rebuilt["trials"]), 4)
        self.assertEqual({(s["variant"], s["profile"]) for s in rebuilt["summary"]},
                         {(kernel, profile) for kernel in ("baseline", "custom") for profile in ("idle", "cpu")})
        for row in rebuilt["summary"]:
            self.assertEqual((row["count"], row["marker_agreement"], row["failed"]), (12, 12, 0))

    def test_offline_cli_rebuilds_every_measurement(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "new report"
            proc = subprocess.run([sys.executable, "-B", "-X", "utf8", ROOT / "timerlab.py", "analyze",
                                   STUDY, "--output", target], cwd=folder, timeout=180,
                                  capture_output=True, encoding="utf-8")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            report = json.loads((target / "report.json").read_text(encoding="utf-8"))
            saved = json.loads((STUDY / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(report, {**saved, "version": VERSION})
            self.assertIn("Explore timer delays under load", proc.stdout)
            self.assertIn("Matched change from idle", (target / "report.md").read_text(encoding="utf-8"))
            html = (target / "report.html").read_text(encoding="utf-8")
            self.assertEqual(html.count("<details>"), 6)
            self.assertEqual(html.count('name="metric"'), 3)
            self.assertEqual(html.count("<td>Unavailable</td>"), 288)
            self.assertNotIn("<script", html)
        self.assertEqual(report["plan"]["repeats"], 4)
        self.assertEqual(len(report["trials"]), 32)
        self.assertEqual(len(report["summary"]), 8)
        self.assertEqual({s["count"] for s in report["summary"]}, {48})
        self.assertEqual({len(c["pairs"]) for c in report["comparisons"]}, {48})
        self.assertEqual(sum(s["eligible"] for s in report["summary"]), 0)
        self.assertEqual(sum(s["marker_agreement"] for s in report["summary"]), 384)
        self.assertEqual(sum(p["rate_ok"] for c in report["comparisons"] for p in c["pairs"]), 286)
        self.assertEqual(len({t["inputs"]["kernel_sha256"] for t in report["trials"]}), 2)
        self.assertEqual(len({t["inputs"]["image_sha256"] for t in report["trials"]}), 1)
        for t in report["trials"]:
            self.assertEqual(t["load"] is None, t["profile"] == "idle")
            if t["load"]:
                self.assertEqual(t["load"]["profile"], t["profile"])
                self.assertGreater(t["load"]["cpu_seconds_per_second"], 0)

    def test_guest_archives_match_extracted_counters_and_verdicts(self):
        extract = runpy.run_path(str(ROOT / "scripts/read-serial.py"))["extract"]
        logs = sorted(STUDY.glob("*/*/serial.log"))
        self.assertEqual(len(logs), 32)
        extra = sorted(INSTALLED.glob("*/*/serial.log"))
        self.assertEqual(len(extra), 4)
        logs.extend(extra)
        for log in logs:
            with self.subTest(boot=log.parent), tempfile.TemporaryDirectory() as folder:
                with redirect_stdout(io.StringIO()):
                    extract(log, Path(folder))
                for entry in Path(folder).iterdir():
                    self.assertEqual(entry.read_bytes(), (log.parent / entry.name).read_bytes())

    def test_incomplete_plan_and_dropped_load_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            shutil.copyfile(STUDY / stress.PLAN, out / stress.PLAN)
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                stress.analyze(out)
            shutil.copyfile(STUDY / "capture-complete.txt", out / "capture-complete.txt")
            with self.assertRaisesRegex(ValueError, "directories"):
                stress.analyze(out)
            self.assertFalse((out / "report.json").exists())

    def test_mixed_binaries_or_profile_cannot_be_taken_for_a_clean_run(self):
        plan = stress._plan(STUDY)
        cpu = Path("cpu/01-oneshot-baseline")
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            guest = shutil.copytree(STUDY / cpu, out / cpu)
            common = {}
            stress._trial(STUDY, plan, 1, "idle", "baseline", set(), common)
            with self.assertRaisesRegex(ValueError, "full one-second"):
                linux_shot.analyze(guest)
            for name, altered in [
                ("stress-worker.sha256", "0"*64 + "  /opt/lab/stress-worker"),
                ("host-boot-id.txt", "different-host"),
                ("stress-work.txt", "profile=memory"),
                ("kernel-cmdline.txt", "lab.shots=only lab.stress=io"),
                ("boot-id.txt", ""),
            ]:
                with self.subTest(name=name):
                    file = guest / name
                    original = file.read_bytes()
                    file.write_text(altered)
                    with self.assertRaises(ValueError):
                        stress._trial(out, plan, 1, "cpu", "baseline", set(), common.copy())
                    file.write_bytes(original)
