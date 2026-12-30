"""Check top-level regressions independently of the per-wait timing comparison."""
from pathlib import Path
import re
import shutil
import tempfile
import unittest

from lab import ROOT, suite_regression
from scripts.compare import compare


PAIR = ROOT / "results/v1-comparison"


class SuiteRegression(unittest.TestCase):
    def copy_pair(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        for name in ("baseline", "custom"):
            shutil.copytree(PAIR / name, folder / name,
                            ignore=shutil.ignore_patterns("serial.log", "kernel.config"))
        return folder

    def test_shared_failures_and_newly_late_cases(self):
        report = suite_regression.evaluate(PAIR)
        self.assertEqual(report["status"], "INCONCLUSIVE")
        self.assertEqual(report["program_status"], "NO_REGRESSION")
        self.assertEqual(report["counts"]["unchanged"], 9)
        self.assertEqual([r["name"] for r in report["cases"] if r["custom"] == "FAIL"],
                         ["nsleep-lat", "set-timer-lat"])
        self.assertEqual(report["kernels"]["baseline"]["release"], "6.8.0-155-generic")
        self.assertEqual(report["kernels"]["custom"]["release"], "6.8.12-timerlab")
        shots = report["one_shot"]
        self.assertEqual((shots["count"], shots["baseline_failed"], shots["custom_failed"]), (12, 1, 12))
        self.assertEqual(len(shots["newly_late"]), 11)
        self.assertEqual(shots["recovered"], [])
        self.assertTrue(all(r["baseline_ns"] < 40_000_000 <= r["custom_ns"] for r in shots["newly_late"]))
        self.assertIn("CLOCK_REALTIME ABSTIME", suite_regression.markdown(report))
        self.assertEqual(compare(PAIR / "baseline", PAIR / "custom"),
                         (PAIR / "comparison.md").read_text(encoding="utf-8").strip())

    def test_recovered_case_does_not_cancel_a_miss_on_another_clock(self):
        root = self.copy_pair()
        tap = (root / "baseline/timers.tap").read_text()
        # Preserve a single miss per kernel but move it to another case.
        other = tap.replace("16850002 ns : [OK]", "40000000 ns : [FAILED]")
        (root / "custom/timers.tap").write_text(other.replace("40471372 ns : [FAILED]", "39999999 ns : [OK]"))
        report = suite_regression.evaluate(root)
        self.assertEqual(report["status"], "INCONCLUSIVE")
        self.assertEqual(len(report["one_shot"]["newly_late"]), 1)
        self.assertEqual(len(report["one_shot"]["recovered"]), 1)
        (root / "custom/timers.tap").write_text(tap)
        self.assertEqual(suite_regression.evaluate(root)["status"], "NO_REGRESSION")

    def test_new_failures_and_timeouts_take_precedence_over_lost_coverage(self):
        root = self.copy_pair()
        tap = root / "custom/timers.tap"
        data = tap.read_text().replace("ok 1 selftests:", "not ok 1 selftests:")
        data = data.replace("ok 2 selftests: timers: nanosleep", "not ok 2 selftests: timers: nanosleep # TIMEOUT")
        data = data.replace("timers: nsleep-lat # exit=1", "timers: nsleep-lat # TIMEOUT")
        tap.write_text(data.replace("ok 9 selftests: timers: rtcpie", "ok 9 selftests: timers: rtcpie # SKIP"))
        (root / "report.json").write_text('{"status":"NO_REGRESSION"}')
        report = suite_regression.evaluate(root)
        self.assertEqual(report["status"], "REGRESSION")
        self.assertEqual(report["counts"]["coverage_loss"], 1)
        self.assertEqual([r["name"] for r in report["cases"] if r["classification"] == "regression"],
                         ["posix_timers", "nanosleep", "nsleep-lat"])

    def test_new_skip_without_timer_details(self):
        root = self.copy_pair()
        tap = root / "custom/timers.tap"
        data = re.sub(r"^# selftests: timers: set-timer-lat.*?^not ok 4 [^\n]*",
                      "ok 4 selftests: timers: set-timer-lat # SKIP", tap.read_text(), flags=re.M | re.S)
        tap.write_text(data.replace("ok 9 selftests: timers: rtcpie", "ok 9 selftests: timers: rtcpie # XFAIL"))
        result = suite_regression.evaluate(root)
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertEqual(result["counts"]["coverage_loss"], 2)
        self.assertIsNone(result["one_shot"])
        self.assertIn("unavailable", suite_regression.markdown(result))

    def test_improvements_and_recovered_cases(self):
        root = self.copy_pair()
        before, after = (root / name / "timers.tap" for name in ("baseline", "custom"))
        data = before.read_text()
        before.write_text(after.read_text())
        after.write_text(data.replace("not ok 3 selftests: timers: nsleep-lat # exit=1",
                                      "ok 3 selftests: timers: nsleep-lat"))
        result = suite_regression.evaluate(root)
        self.assertEqual(result["status"], "NO_REGRESSION")
        self.assertEqual(result["counts"]["improvement"], 1)
        self.assertEqual(len(result["one_shot"]["recovered"]), 11)
        self.assertEqual(result["one_shot"]["newly_late"], [])

    def test_crashed_program_cannot_hide_a_top_level_regression(self):
        root = self.copy_pair()
        stock, custom = (root / name / "timers.tap" for name in ("baseline", "custom"))
        passed = stock.read_text().replace("not ok 4 selftests: timers: set-timer-lat # exit=1",
                                           "ok 4 selftests: timers: set-timer-lat")
        stock.write_text(re.sub(r"max latency:\s+\d+ ns : \[FAILED\]", "max latency: 1 ns : [OK]", passed))
        custom.write_text(re.sub(r"^# selftests: timers: set-timer-lat.*?(?=^not ok 4 )",
                                 "# selftests: timers: set-timer-lat\n# Aborted\n",
                                 custom.read_text(), flags=re.M | re.S))
        result = suite_regression.evaluate(root)
        self.assertEqual(result["status"], "REGRESSION")
        self.assertIsNone(result["one_shot"])

    def test_missing_baseline_coverage_cannot_clear_a_failure(self):
        root = self.copy_pair()
        stock = root / "baseline/timers.tap"
        stock.write_text(stock.read_text().replace("not ok 3 selftests: timers: nsleep-lat # exit=1",
                                                   "ok 3 selftests: timers: nsleep-lat # SKIP"))
        self.assertEqual(suite_regression.evaluate(root)["status"], "INCONCLUSIVE")

    def test_reject_mismatched_and_incomplete_inputs(self):
        root = self.copy_pair()
        for name, edit in [
            ("boot-id.txt", lambda _: (root / "baseline/boot-id.txt").read_text()),
            ("test-files.sha256", lambda s: s[1:]),
            ("clocksource.txt", lambda _: "hpet"),
            ("host-manifest.txt", lambda s: s.replace("-smp 2", "-smp 1")),
            ("runner-exit.txt", lambda _: ""),
            ("timers.tap", lambda s: s.replace("1..9", "1..8")),
            ("timers.tap", lambda s: s.replace("ONE-SHOT max latency:", "bad:", 1)),
        ]:
            with self.subTest(name=name):
                path = root / "custom" / name
                original = path.read_text()
                path.write_text(edit(original))
                with self.assertRaises(ValueError):
                    suite_regression.evaluate(root)
                path.write_text(original)
