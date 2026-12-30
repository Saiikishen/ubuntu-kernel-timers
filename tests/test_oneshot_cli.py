"""Public one-shot CLI, threshold semantics and conservative attribution."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from lab import BOUND_NS, ROOT
from lab.oneshot import ARCHIVE, _diagnose


class OneShotCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def cli(self, *args, expected=0):
        p = subprocess.run([sys.executable, "-B", "-X", "utf8", ROOT / "timerlab.py", *args],
                           cwd=self.work, capture_output=True, encoding="utf-8", timeout=180)
        self.assertEqual(p.returncode, expected, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def test_archive_includes_separate_original_and_activity_controls(self):
        dest = self.work / "one shot"
        self.cli("oneshot", "--output", dest, "--fail-on-test", expected=1)
        report = json.loads(self.cli("report", dest, "--json"))
        p = report["paired"]
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual((p["pairs"], p["cases"], p["failed"]), (7, 168, 60))
        self.assertEqual((p["marker_agreement"], p["externally_corroborated"]), (108, 0))
        self.assertEqual((p["traced"], p["candidates"]), (96, 90))
        self.assertEqual(p["reasons"], {"raw_uncertain": 60})
        self.assertEqual((p["clock_stretch_supported"], p["inconclusive"]), (0, 60))
        self.assertEqual((p["outer_only"], p["failed_candidates"], p["negative_residuals"]), (168, 47, 23))
        self.assertEqual((p["matched"], p["overlapping"]), (84, 50))
        self.assertEqual(len(report["evidence"]), 168)
        self.assertEqual([p["settings"]["default"][g]["failed"] for g in ("baseline", "custom")], [1, 59])
        self.assertEqual(p["settings"]["periodic"]["custom"]["failed"], 0)
        self.assertEqual(report["controls"]["native"]["cases"], 96)
        self.assertEqual(report["controls"]["activity"]["prior_interrupts"], 113)
        self.assertIn("report.html", self.cli("report", dest))
        html = (dest / "report.html").read_text(encoding="utf-8")
        self.assertEqual(html, (ARCHIVE / "report.html").read_text(encoding="utf-8"))
        archived = json.loads((ARCHIVE / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report, {**archived, "version": report["version"]})
        self.assertEqual(html.count('<tr id="case-'), 168)
        self.assertEqual(html.count("<details>"), 168)
        self.assertEqual(html.count("After subtracting stretch"), 90)
        self.assertEqual(html.count("RAW upper bound only"), 168)
        for name in ("cases.tsv", "boots.tsv", "matched.tsv", "native/native-boots.tsv"):
            self.assertEqual((dest / name).read_bytes(), (ARCHIVE / name).read_bytes())

    def test_one_pair_never_uses_cached_results(self):
        source = self.work / "capture"
        shutil.copytree(ARCHIVE / "03", source / "03")
        (source / "cases.tsv").write_text("stale")
        dest = self.work / "new"
        self.cli("oneshot", source, "--output", dest, "--fail-on-test")
        result = json.loads((dest / "report.json").read_text())
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["paired"]["cases"], 24)
        self.assertEqual(result["paired"]["traced"], 0)
        self.assertIsNone(result["paired"]["settings"]["periodic"]["baseline"]["median_countdown_ns"])
        self.assertEqual(result["controls"], {})
        self.assertEqual((source / "cases.tsv").read_text(), "stale")
        self.cli("oneshot", source, "--output", dest, expected=2)
        self.cli("oneshot", source, "--output", source / "new", expected=2)
        self.cli("oneshot", "--output", ARCHIVE / "new", expected=2)
        self.assertFalse((source / "new").exists())

    def test_plain_pair_has_late_timers_but_no_timer_attribution(self):
        dest = self.work / "plain"
        self.cli("oneshot", ARCHIVE / "07", "--output", dest)
        report = json.loads((dest / "report.json").read_text())
        self.assertEqual(report["paired"]["reasons"], {"raw_uncertain": 13})
        self.assertEqual(report["paired"]["candidates"], 0)
        self.assertEqual(report["paired"]["clock_stretch_supported"], 0)

    def test_missing_inputs_do_not_disappear_from_the_study(self):
        source = self.work / "pairs"
        shutil.copytree(ARCHIVE / "03", source / "03")
        (source / "04/custom").mkdir(parents=True)
        self.assertIn("Missing pair.txt", self.cli("oneshot", source, "--output", self.work / "bad", expected=2))
        damaged = source / "03/custom/timers.tap"
        damaged.write_text(damaged.read_text().split("# Totals:")[0])
        self.assertIn("selftest totals", self.cli("oneshot", source / "03", "--output",
                                                  self.work / "partial", expected=2))
        self.assertFalse((self.work / "partial/report.json").exists())

    def test_guest_setting_and_supplemental_verdict_must_match_inputs(self):
        source = self.work / "pairs"
        shutil.copytree(ARCHIVE / "03", source / "03")
        cmdline = source / "03/custom/kernel-cmdline.txt"
        original = cmdline.read_text()
        cmdline.write_text(original.replace("nohz=off", ""))
        self.assertIn("unexpected guest tick mode", self.cli(
            "oneshot", source, "--output", self.work / "wrong-setting", expected=2))
        cmdline.write_text(original)
        shutil.copytree(ARCHIVE / "activity", source / "activity")
        tap = source / "activity/timers.tap"
        lines = tap.read_text().splitlines()
        i = next(i for i, line in enumerate(lines) if "ONE-SHOT max latency" in line)
        lines[i] = lines[i].split(" : [")[0] + (" : [FAILED]" if "[OK]" in lines[i] else " : [OK]")
        tap.write_text("\n".join(lines))
        self.assertIn("invalid latency verdict", self.cli(
            "oneshot", source, "--output", self.work / "wrong-verdict", expected=2))


class Evidence(unittest.TestCase):
    def test_inclusive_limit_and_ambiguous_evidence(self):
        case = dict(pair="01", guest="custom", clock="CLOCK_TAI", flags="ABSTIME",
                    late_ns=str(BOUND_NS), lapic="candidate", stretch_est_ns="1",
                    deadline_late_est_ns=str(BOUND_NS))
        self.assertEqual(_diagnose(case, BOUND_NS, BOUND_NS)["diagnosis"], "host_clock_stretch")
        self.assertEqual(_diagnose(case, BOUND_NS-1, BOUND_NS)["reason"], "raw_uncertain")
        self.assertEqual(_diagnose(case, 0, BOUND_NS-1)["reason"], "raw_conflict")
        self.assertEqual(_diagnose(case, None, BOUND_NS)["reason"], "raw_uncertain")
        for observed, model in [(89_406_000, 89_600_000), (89_600_000, 89_406_000)]:
            trial = dict(case, late_ns=str(observed), deadline_late_est_ns=str(model),
                         stretch_est_ns="89502000")
            diagnosis = _diagnose(trial, observed, observed)
            self.assertEqual(diagnosis["reason"], "negative_residual")
            self.assertEqual(diagnosis["diagnosis"], "inconclusive")
            self.assertEqual(min(diagnosis["guest_residual_ns"], diagnosis["model_residual_ns"]), -96_000)
        for change in (dict(lapic="injections_2"), dict(stretch_est_ns="0"),
                       dict(deadline_late_est_ns=str(BOUND_NS-1)), dict(late_ns=str(BOUND_NS+1))):
            result = _diagnose({**case, **change}, BOUND_NS, BOUND_NS+1)
            self.assertEqual(result["diagnosis"], "inconclusive")
