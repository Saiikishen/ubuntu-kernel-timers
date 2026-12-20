"""Cross-platform capture plan, provenance and replay checks, with real RAW markers."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from lab import ROOT, linux_host, linux_report
import timerlab


class LinuxHost(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", ROOT / "timerlab.py", *args],
                                cwd=self.work, capture_output=True, encoding="utf-8", timeout=90)
        self.assertEqual(result.returncode, expected, result.stderr + result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout + result.stderr

    def archive(self, pair="07"):
        source = self.work / "capture"
        source.mkdir()
        for guest in ("baseline", "custom"):
            shutil.copytree(ROOT / "results/oneshot" / pair / guest, source / ("01-oneshot-" + guest))
        boot = (source / "01-oneshot-baseline/host-boot-id.txt").read_text().strip()
        plan = dict(workloads=["oneshot"], variants=["baseline", "custom"], repeats=1,
                    setting="periodic" if pair == "03" else "default", machine=linux_host.MACHINE,
                    host=dict(release="6.6-test-microsoft", kind="wsl", clocksource="tsc", boot_id=boot))
        (source / "linux-host.json").write_text(json.dumps(plan))
        (source / "capture-complete.txt").write_text(boot)
        return source

    def test_wsl_and_unsupported_live_arguments(self):
        self.assertEqual(linux_host.classify("6.6-microsoft", "", False, True, "kvm"), "wsl")
        self.assertEqual(linux_host.classify("6.8", "", True, False, "none"), "wsl")
        self.assertEqual(linux_host.classify("6.8", "", False, True, "unavailable"), "virtualized-linux")
        self.assertEqual(linux_host.classify("6.8", "", False, False, "docker"), "virtualized-linux")
        self.assertEqual(linux_host.classify("6.8", "", False, False, "none"), "linux-no-virtualization-detected")
        for flags in (["--host", "wsl", "--periodic"], ["--host", "linux", "--distro", "Ubuntu"],
                      ["--host", "linux", "--repeat", "0"], ["--offline", "--host", "linux"],
                      ["--host", "linux", "--compare", "--workload", "nsleep"]):
            self.cli("doctor", *flags, expected=2)

    def test_preflight_refuses_silent_wsl_fallback(self):
        args = timerlab.parser().parse_args(["doctor", "--host", "linux"])
        with patch("sys.platform", "linux"), patch("platform.machine", return_value="x86_64"), \
                patch("os.geteuid", return_value=1000, create=True), \
                patch.object(linux_host, "identity", return_value={"kind": "wsl"}):
            with self.assertRaisesRegex(ValueError, "WSL detected"):
                linux_host.preflight(args)

    def test_linux_round_trip_with_distinct_host_and_guest_verdicts(self):
        source = self.archive()
        (source / "report.json").write_text("stale")
        dest = self.work / "checked"
        self.cli("analyze", source, "--fail-on-test", "--output", dest, expected=1)
        report = json.loads(self.cli("report", dest, "--json"))
        self.assertEqual(report["mode"], "linux")
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual([t["summary"]["failed"] for t in report["trials"]], [1, 12])
        self.assertEqual(report["one_shot_pairs"][0]["total"], 12)
        self.assertIn("## Failures and marker discrepancies", self.cli("report", dest))
        self.assertEqual([len(t["reference"]["same_failed_cases"]) for t in report["trials"]], [1, 12])
        self.assertTrue(all(not t["reference"]["differences"] for t in report["trials"]))
        self.assertIn("WSL control", self.cli("report", dest))
        self.assertEqual((source / "report.json").read_text(), "stale")

    def test_pass_and_reference_differences(self):
        source = self.archive("03")
        for host in source.glob("01-*/host-manifest.txt"):
            original = host.read_text()
            digest = next(x.split("=")[1] for x in original.splitlines() if x.startswith("qemu_sha256="))
            host.write_text(original.replace(digest, "1" * 64))
        dest = self.work / "checked"
        self.cli("analyze", source, "--fail-on-test", "--output", dest)
        report = json.loads((dest / "report.json").read_text())
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["trials"][0]["reference"]["differences"], ["qemu_sha256"])

    def test_invalid_manifests_cannot_drop_or_mix_boots(self):
        source = self.archive()
        custom = source / "01-oneshot-custom"
        baseline = source / "01-oneshot-baseline"
        for path, replacement in [(source / "capture-complete.txt", "wrong"),
                                  (custom / "boot-id.txt", (baseline / "boot-id.txt").read_text()),
                                  (custom / "host-boot-id.txt", "different"),
                                  (custom / "host-manifest.txt", (baseline / "host-manifest.txt").read_text())]:
            old = path.read_bytes()
            path.write_text(replacement)
            with self.assertRaises(ValueError):
                linux_report.analyze(source)
            self.assertFalse((source / "report.json").exists())
            path.write_bytes(old)
        (source / "capture-complete.txt").unlink()
        self.cli("analyze", source, "--output", self.work / "incomplete", expected=2)
        self.assertFalse((self.work / "incomplete/report.json").exists())

    def test_plan_cannot_hide_a_failing_custom_guest(self):
        source = self.archive()
        plan = json.loads((source / linux_report.PLAN).read_text())
        plan["variants"].pop()
        (source / linux_report.PLAN).write_text(json.dumps(plan))
        self.assertIn("Guest folders", self.cli("analyze", source, "--output", self.work / "lost", expected=2))

    def test_stock_sleep_and_nested_host_notice(self):
        source = self.work / "nested"
        d = source / "01-nsleep-baseline"
        shutil.copytree(ROOT / "results/tick-nsleep/controls/default", d)
        host = dict(kind="virtualized-linux", boot_id="example", release="test", clocksource="kvm-clock")
        plan = dict(host=host, workloads=["nsleep"], variants=["baseline"], repeats=1,
                    setting="default", machine=linux_host.MACHINE)
        (source / linux_report.PLAN).write_text(json.dumps(plan))
        (source / linux_report.DONE).write_text("example")
        (source / linux_report.PARENT).write_text("WSL2 outer kernel")
        (d / "host-boot-id.txt").write_text("example")
        with (d / "host-manifest.txt").open("a") as f:
            f.write("\nvariant=baseline\n")
        (d / "archive-recovery.txt").write_text("test recovery diagnostic")
        dest = self.work / "result"
        self.assertIn("inside WSL", self.cli("analyze", source, "--output", dest))
        self.assertIn("Serial export warning", self.cli("report", dest))
        trial, = json.loads((dest / "report.json").read_text())["trials"]
        self.assertEqual(trial["summary"]["failed"], 6)
        self.assertEqual(trial["summary"]["confirmed"], 6)
        self.assertEqual(trial["reference"]["differences"], [])
        self.assertEqual(linux_host.variants_for({"variants": ["baseline", "custom"]}, "nsleep"), ["baseline"])
