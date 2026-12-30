"""Exercise the public interface with the published, real timer events."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import timerlab
from lab import VERSION

ROOT = Path(__file__).resolve().parents[1]


class TimerLab(unittest.TestCase):
    def test_installed_and_checkout_run_locations(self):
        self.assertEqual(timerlab.runs_directory(), ROOT / "runs")
        with patch.object(timerlab, "INSTALLED", True):
            with patch.dict(os.environ, XDG_STATE_HOME=str(self.work)):
                self.assertEqual(timerlab.runs_directory(), self.work / "timerlab/runs")
            for state in ("", "relative"):
                with patch.dict(os.environ, XDG_STATE_HOME=state):
                    self.assertEqual(timerlab.runs_directory(), Path.home() / ".local/state/timerlab/runs")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def cli(self, *args, expected=0):
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT / "timerlab.py"), *map(str, args)],
                              cwd=self.work, capture_output=True, encoding="utf-8", timeout=180)
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        return proc.stdout

    def test_replay_rebuilds_real_verdicts_and_separates_boots(self):
        dest = self.work / "results with spaces"
        self.cli("doctor", "--offline")
        self.cli("replay", "--output", dest)
        report = json.loads(self.cli("report", dest, "--json"))
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["regression"]["status"], "INCONCLUSIVE")
        self.assertEqual(report["regression"]["kind"], "suite")
        self.assertIn("Kernel regression check", self.cli("report", dest))
        self.assertEqual(report["failed_clocks"], 7)
        trials = report["trials"]
        self.assertEqual([t["groups"] for t in trials], [8, 11])
        self.assertEqual([t["agreement"] for t in trials], [8, 11])
        self.assertEqual([t["diagnosis"]["clock_stretch_supported"] for t in trials], [3, 1])
        self.assertEqual([t["failures_above_bound_both_receivers"] for t in trials], [4, 1])
        self.assertTrue(all(t["diagnosis"]["externally_corroborated"] ==
                            t["failures_above_bound_both_receivers"] for t in trials))
        self.assertNotIn("oneshot", report)
        self.assertEqual(sum(t["timers"] for t in trials), 190)
        self.assertEqual(sum(t["unique_injections"] for t in trials), 180)
        self.assertEqual(max(t["max_error_ns"] for t in trials), 546264)
        self.assertEqual(report["discipline"], {"writes": 176, "tasks": ["chronyd"]})
        self.assertFalse(report["clocks"]["same_boot_verified"])
        self.assertEqual(report["clocks"]["steps"]["joined_to_ntp"], 7)
        self.assertIn("Separate clock study", self.cli("report", dest))
        for index, rep in enumerate(("rep1", "rep2-repeat")):
            name = "nsleep-countdown-groups.tsv"
            actual = dest / trials[index]["directory"] / name
            archived = ROOT / "results/tick-nsleep/kvm-clock" / rep / name
            self.assertEqual(actual.read_text(), archived.read_text())
        self.assertEqual((dest / "comparison.md").read_text(encoding="utf-8").strip(),
                         (ROOT / "results/comparison.md").read_text(encoding="utf-8").strip())

    def test_single_capture_keeps_diagnosis_distinct_from_tool_failure(self):
        source = ROOT / "results/tick-nsleep/kvm-clock/rep1"
        dest = self.work / "new"
        self.cli("analyze", source, "--output", dest, "--fail-on-test", expected=1)
        result = json.loads((dest / "report.json").read_text())
        self.assertEqual(result["failed_clocks"], 5)
        self.assertNotIn("clocks", result)
        # A copied summary cannot hide a missing raw trace.
        (dest / "guest/host-trace.txt.gz").unlink()
        self.cli("analyze", dest, "--output", self.work / "incomplete", expected=2)
        self.assertFalse((self.work / "incomplete/report.json").exists())

    def test_new_output_only(self):
        self.cli("replay", "--output", self.work, expected=2)
        self.cli("replay", "--output", ROOT / "results/replacement", expected=2)
        self.cli("analyze", self.work, "--output", self.work / "recursive", expected=2)
        self.assertEqual(list(self.work.iterdir()), [])

    def test_simultaneous_live_capture(self):
        source = ROOT / "results/v1-live"
        dest = self.work / "simultaneous"
        self.cli("analyze", source, "--output", dest)
        saved = json.loads((source / "report.json").read_text())
        result = json.loads((dest / "report.json").read_text())
        # The original capture predates per-group diagnoses. Compare every
        # original measurement without rewriting the published fixture.
        self.assertEqual(result["version"], VERSION)
        self.assertEqual(saved["version"], "1.0.0")
        new = result["trials"][0].pop("diagnosis")
        self.assertEqual(new["clock_stretch_supported"], 0)
        self.assertEqual(new["inconclusive"], 6)
        # v1 counted three absolute groups whose external markers enclose
        # the guest reads. Only three relative loops have a usable lower bound.
        field = "failures_above_bound_both_receivers"
        self.assertEqual(saved["trials"][0].pop(field), 6)
        self.assertEqual(result["trials"][0].pop(field), 3)
        self.assertEqual(new["externally_corroborated"], 3)
        self.assertEqual(result, {**saved, "version": VERSION})
        self.assertTrue(result["clocks"]["same_boot_verified"])
        self.assertEqual(result["clocks"]["steps"]["joined_to_ntp"], 4)
        self.assertEqual(result["trials"][0]["agreement"], 9)


if __name__ == "__main__":
    unittest.main()
