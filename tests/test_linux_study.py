"""Rebuild the published Linux host experiment from the five guest captures."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

from lab import BOUND_NS, ROOT, VERSION, linux_report


STUDY = ROOT / "results/linux-kvm"


class LinuxStudy(unittest.TestCase):
    def test_published_comparison_matches_rebuilt_html(self):
        subprocess.run([sys.executable, "-B", ROOT / "scripts/build-linux-view.py", "--check"],
                       check=True, timeout=90)

    def replay(self, name):
        source = STUDY / name
        with tempfile.TemporaryDirectory() as work:
            out = Path(work)
            linux_report.import_capture(source, out)
            self.assertFalse((out / "report.json").exists())
            linux_report.analyze(out)
            result = json.loads((out / "report.json").read_text(encoding="utf-8"))
        saved = json.loads((source / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(result, {**saved, "version": VERSION})
        self.assertEqual(result["status"], "INCONCLUSIVE" if name == "ubuntu-sleep" else "FAIL")
        for t in result["trials"]:
            self.assertEqual(t["reference"]["differences"], [])
            self.assertEqual(t["summary"]["confirmed"], 0)
        return result

    def test_one_shot_host_comparison(self):
        direct = self.replay("wsl-control")
        nested = self.replay("paired-ubuntu")
        wsl = direct["plan"]["host"]
        ubuntu = nested["plan"]["host"]
        self.assertEqual(wsl["kind"], "wsl")
        self.assertEqual(ubuntu["kind"], "virtualized-linux")
        self.assertEqual(ubuntu["wsl_parent"], wsl["release"])
        for report, failed, agreement, overlap in ((direct, [0, 9], [12, 3], 5), (nested, [3, 0], [8, 11], 0)):
            trials = report["trials"]
            self.assertEqual([t["variant"] for t in trials], ["baseline", "custom"])
            self.assertEqual([t["summary"]["failed"] for t in trials], failed)
            self.assertEqual([t["summary"]["agreement"] for t in trials], agreement)
            self.assertTrue(all(r["raw_lower_ns"] is None for t in trials for r in t["measurement"]["rows"]))
            self.assertEqual([t["reference"]["failed"] for t in trials], [1, 12])
            self.assertEqual(report["one_shot_pairs"], [dict(round="01", overlapping=overlap, total=12)])
        custom = direct["trials"][1]["measurement"]["rows"]
        failed_rates = [c["host_mono_ms_per_raw_s"] for c in custom if c["verdict"] == "FAILED"]
        passed_rates = [c["host_mono_ms_per_raw_s"] for c in custom if c["verdict"] == "OK"]
        self.assertLess(max(failed_rates), min(passed_rates))
        self.assertEqual([t["summary"]["ticks"] for t in nested["trials"]], [[10000], [10000]])

    def test_stock_sleep_failure_is_sensitive_to_markers(self):
        report = self.replay("ubuntu-sleep")
        self.assertIn("wsl_parent", report["plan"]["host"])
        trial, = report["trials"]
        self.assertEqual(trial["variant"], "baseline")
        self.assertIn("archive_recovery", trial)
        measured = trial["measurement"]
        self.assertEqual((measured["groups"], measured["marker_agreement"]), (59, 28))
        self.assertEqual(measured["probe_status"], "FAIL")
        self.assertEqual(measured["status"], "INCONCLUSIVE")
        self.assertEqual(measured["inconclusive_groups"], 1)
        self.assertEqual((measured["one_second_failed"], measured["one_second_groups"]), (1, 11))
        failure, = [g for g in measured["details"] if g["verdict"] == "FAIL"]
        self.assertEqual((failure["clock"], failure["mode"]), ("CLOCK_BOOTTIME_ALARM", "relative"))
        self.assertEqual(failure["above_limit"], 2)
        self.assertTrue(failure["marker_sensitive"])
        self.assertEqual(failure["assessment"], "INCONCLUSIVE")
        self.assertEqual(failure["external"], "uncertain")
        self.assertEqual(failure["qemu_writes_mean_ns"], 132_498)
        self.assertEqual(failure["loop_minus_markers_ns"], 34_127_938)
        self.assertIn("34.128 ms", linux_report.markdown(report))
        self.assertGreater(failure["raw_lower_ns"], BOUND_NS)
        self.assertLess(failure["inner_mean_ns"], BOUND_NS)
        self.assertLess(failure["observed_ns"] - failure["marker_mean_ns"], BOUND_NS)

    def test_serial_archives_match_all_five_boots(self):
        extract = runpy.run_path(str(ROOT / "scripts/read-serial.py"))["extract"]
        logs = sorted(STUDY.glob("*/*/serial.log"))
        self.assertEqual(len(logs), 5)
        boots = set()
        for log in logs:
            with self.subTest(guest=log.parent.name), tempfile.TemporaryDirectory() as work:
                dest = Path(work)
                with redirect_stdout(io.StringIO()):
                    extract(log, dest)
                boots.add((dest / "boot-id.txt").read_text().strip())
                for path in dest.iterdir():
                    original = log.parent / path.name
                    if path.name == "archive-recovery.txt":
                        # This note is generated on the analyzing host with native newlines.
                        self.assertEqual(path.read_text(), original.read_text())
                    else:
                        self.assertEqual(path.read_bytes(), original.read_bytes(), path.name)
        self.assertEqual(len(boots), 5)
