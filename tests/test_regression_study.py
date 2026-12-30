"""Reproduce the recorded measurements and check the revised evidence rules."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import runpy
from statistics import median
import tempfile
import unittest

from lab import ROOT, linux_report, regression


STUDY = ROOT / "results/regression"


class RegressionStudy(unittest.TestCase):
    def replay(self, source, published):
        result = regression.evaluate(source)
        saved = json.loads((published / "report.json").read_text(encoding="utf-8"))
        saved.pop("version")
        self.assertEqual(saved, dict(mode="regression", **result))
        return result

    def test_archived_guest_measurements_under_revised_policy(self):
        suite = self.replay(ROOT / "results/v1-comparison", STUDY / "suite")
        self.assertEqual(suite["status"], "INCONCLUSIVE")
        self.assertEqual(suite["program_status"], "NO_REGRESSION")
        for setting, misses, medians in [
            ("default", 5, [0.799, 11.957]),
            ("periodic", 0, [0.223, 0.155]),
        ]:
            with self.subTest(setting=setting), tempfile.TemporaryDirectory() as tmp:
                # Import only raw captures so a cached result cannot satisfy the check.
                linux_report.import_capture(STUDY / setting, Path(tmp))
                result = self.replay(Path(tmp), STUDY / setting / "regression")
                self.assertEqual(result["kernels"], suite["kernels"])
                self.assertEqual((result["setting"], result["status"]), (setting, "INCONCLUSIVE"))
                self.assertEqual(result["measurements"]["eligible"], 0)
                self.assertEqual(result["measurements"]["excluded_by_reason"]["missing_inner_markers"], 36)
                self.assertEqual(result["counts"]["inconclusive"], 12)
                pairs = [p for case in result["cases"] for p in case["pairs"]]
                self.assertEqual(len(pairs), 36)  # Two guests per pair, 72 waits per setting.
                self.assertFalse(any(p["baseline_failed"] for p in pairs))
                late = [p for p in pairs if p["custom_failed"]]
                self.assertEqual(len(late), misses)
                self.assertTrue(all("host_clock" in p["exclusions"] for p in late))
                self.assertEqual([round(median(p[key] for p in pairs) / 1e6, 3)
                                  for key in ("baseline_ns", "custom_ns")], medians)

    def test_twelve_distinct_serial_archives_match_guest_files(self):
        extract = runpy.run_path(str(ROOT / "scripts/read-serial.py"))["extract"]
        logs = sorted(STUDY.glob("*/*/serial.log"))
        self.assertEqual(len(logs), 12)
        boots = set()
        for log in logs:
            with self.subTest(guest=log.parent), tempfile.TemporaryDirectory() as tmp:
                with redirect_stdout(io.StringIO()):
                    extract(log, Path(tmp))
                boots.add((Path(tmp) / "boot-id.txt").read_text().strip())
                for entry in Path(tmp).iterdir():
                    self.assertEqual(entry.read_bytes(), (log.parent / entry.name).read_bytes(), entry.name)
        self.assertEqual(len(boots), 12)
