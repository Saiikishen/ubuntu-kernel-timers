"""Recompute the published hardware study, including Windows observations."""
import json
import subprocess
import sys
import unittest

from lab import ROOT, linux_report


class ClockReview(unittest.TestCase):
    def test_rebuild_audit_from_captures(self):
        script = ROOT / "experiments/clock-review/audit.py"
        result = subprocess.run([sys.executable, "-B", script], cwd=script.parent,
                                capture_output=True, encoding="utf-8", timeout=90)
        self.assertEqual(result.returncode, 0, result.stderr)
        actual = json.loads(result.stdout)
        self.assertEqual(actual, json.loads((ROOT / "results/clock-review/audit.json").read_text()))
        for key in ("original", "delay", "full", "pm"):
            for side in ("baseline", "custom"):
                record = actual[key][side]
                self.assertEqual(record["inside_bounds"], 36)
                self.assertEqual(record["confirmed"], 36)
        self.assertEqual(actual["original"]["adjtimex"]["tick_9167"], 122)
        windows = actual["windows"]
        self.assertGreater(windows["observer_tick_range"][0], 9167)
        lo, hi = windows["observer"]["raw_ms_per_qpc_s"]
        self.assertLess(lo, 1000)
        self.assertGreater(hi, 1000)
        self.assertEqual(windows["periodic"]["hpet-3"]["raw_late"], 5)
        self.assertEqual(windows["periodic"]["hpet-3"]["guest_late"], 0)

    def test_paired_sleep_control(self):
        data = linux_report.read_capture(ROOT / "results/clock-review/sleep")
        self.assertTrue(data["plan"]["pair_nsleep"])
        self.assertEqual(data["status"], "PASS")
        self.assertEqual(len(data["trials"]), 2)
        for trial in data["trials"]:
            self.assertEqual(trial["summary"]["count"], 60)
            self.assertEqual(trial["summary"]["agreement"], 30)
