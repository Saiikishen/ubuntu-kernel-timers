"""Use the same CLI and process exit codes as a CI job."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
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

    def test_suite_gate_ignores_shared_failures_and_fails_on_injected_regression(self):
        dest = self.work / "functional"
        self.cli("regress", "--fail-on-regression", "--output", dest)
        summary = json.loads(self.cli("report", dest, "--json"))
        self.assertEqual(summary["status"], "NO_REGRESSION")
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
