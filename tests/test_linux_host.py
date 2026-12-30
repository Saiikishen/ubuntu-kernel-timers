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

    def test_pinned_masks_follow_launch_order_on_replay(self):
        src = self.archive()
        planfile = src / linux_report.PLAN
        plan = json.loads(planfile.read_text())
        for bad in (None, "0,1:2,3", [[0, 1]], [[0, 1], [2]], [[0, 1], [2, 2]],
                    [[0, 1], [1, 2]], [[False, 1], [2, 3]], [[-1, 1], [2, 3]]):
            planfile.write_text(json.dumps(dict(plan, cpu_sets=bad)))
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "pin-cpus"):
                linux_report.read_capture(src)
        masks = linux_host.cpu_sets("0,1:2,3", 2, {0, 1, 2, 3})
        for bad in ("0,1:2,4", "0,1:2,3,", "0,1:1,2"):
            with self.assertRaisesRegex(ValueError, "pin-cpus"):
                linux_host.cpu_sets(bad, 2, {0, 1, 2, 3})
        planfile.write_text(json.dumps(dict(plan, cpu_sets=masks)))
        with self.assertRaisesRegex(ValueError, "CPU set"):
            linux_report.read_capture(src)
        planfile.write_text(json.dumps(dict(plan, repeats=2, cpu_sets=masks)))
        for variant, odd, even in [("baseline", "0,1", "2,3"), ("custom", "2,3", "0,1")]:
            first = src / ("01-oneshot-" + variant)
            second = src / ("02-oneshot-" + variant)
            shutil.copytree(first, second)
            (second / "boot-id.txt").write_text("fixture-" + variant)
            (first / "cpu-set.txt").write_text(odd)
            (second / "cpu-set.txt").write_text(even)
        md = linux_report.markdown(linux_report.read_capture(src))
        self.assertIn("--pin-cpus 0,1:2,3", md)
        self.assertIn("swap masks on even rounds", md)
        (src / "02-oneshot-custom/cpu-set.txt").write_text("2,3")
        with self.assertRaisesRegex(ValueError, "mismatched CPU set"):
            linux_report.read_capture(src)
        planfile.write_text(json.dumps(dict(plan, repeats=2)))
        with self.assertRaisesRegex(ValueError, "Unexpected CPU set"):
            linux_report.read_capture(src)

    def test_shots_only_binds_plan_host_guest_and_tap(self):
        src = self.archive()
        planfile = src / linux_report.PLAN
        plan = json.loads(planfile.read_text())
        for bad in (1, "yes", None):
            planfile.write_text(json.dumps(dict(plan, shots_only=bad)))
            with self.assertRaisesRegex(ValueError, "Invalid Linux capture plan"):
                linux_report.read_capture(src)
        planfile.write_text(json.dumps(dict(plan, shots_only=True, workloads=["oneshot", "nsleep"])))
        with self.assertRaisesRegex(ValueError, "Invalid Linux capture plan"):
            linux_report.read_capture(src)
        planfile.write_text(json.dumps(dict(plan, shots_only=True)))
        with self.assertRaisesRegex(ValueError, "One-shot workload"):
            linux_report.read_capture(src)
        for trial in src.glob("01-oneshot-*"):
            cmd = trial / "kernel-cmdline.txt"
            cmd.write_text(cmd.read_text().strip() + " lab.shots=only\n")
        with self.assertRaisesRegex(ValueError, "host manifest"):
            linux_report.read_capture(src)
        for manifest in src.glob("01-oneshot-*/host-manifest.txt"):
            manifest.write_text(manifest.read_text().rstrip() + "\\ lab.shots=only\n")
        with self.assertRaisesRegex(ValueError, "periodic workload"):
            linux_report.read_capture(src)
        for tap in src.glob("01-oneshot-*/timers.tap"):
            tap.write_text("".join(s for s in tap.read_text().splitlines(True) if "PERIODIC" not in s))
        self.assertIn("One-shot only", linux_report.markdown(linux_report.read_capture(src)))
        planfile.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, "One-shot workload"):
            linux_report.read_capture(src)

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
        self.assertEqual(trial["summary"]["confirmed"], 5)
        self.assertEqual(trial["reference"]["differences"], [])
        self.assertEqual(linux_host.variants_for({"variants": ["baseline", "custom"]}, "nsleep"), ["baseline"])

    def test_nsleep_pair_requires_explicit_plan_and_distinct_kernels(self):
        # Exercise plan, folder and manifest checks with temporary fixture
        # copies only. No measured result is inferred from the duplicate data.
        src = self.work / "sleep-pair"
        src.mkdir()
        linux_report.import_capture(ROOT / "results/linux-kvm/ubuntu-sleep", src)
        planfile = src / linux_report.PLAN
        plan = json.loads(planfile.read_text())
        plan["variants"] = ["baseline", "custom"]
        for bad in (False, "yes", 1):
            planfile.write_text(json.dumps(dict(plan, pair_nsleep=bad)))
            with self.assertRaisesRegex(ValueError, "Invalid Linux capture plan"):
                linux_report.read_capture(src)
        planfile.write_text(json.dumps(dict(plan, pair_nsleep=True)))
        with self.assertRaisesRegex(ValueError, "folders"):
            linux_report.read_capture(src)
        custom = src / "01-nsleep-custom"
        shutil.copytree(src / "01-nsleep-baseline", custom)
        (custom / "boot-id.txt").write_text("fixture-custom")
        manifest = custom / "host-manifest.txt"
        with self.assertRaisesRegex(ValueError, "sleep VM settings"):
            linux_report.read_capture(src)
        manifest.write_text(manifest.read_text().replace("variant=baseline", "variant=custom"))
        with self.assertRaisesRegex(ValueError, "different kernel images"):
            linux_report.read_capture(src)
        original = next(x for x in manifest.read_text().splitlines() if x.startswith("kernel_sha256="))
        manifest.write_text(manifest.read_text().replace(original, "kernel_sha256=" + "a" * 64))
        result = linux_report.read_capture(src)
        self.assertEqual([t["variant"] for t in result["trials"]], ["baseline", "custom"])
        self.assertIsNone(result["trials"][1]["reference"])
        self.assertFalse(result["one_shot_pairs"])

    def test_nsleep_pair_launches_requested_variants(self):
        host = dict(boot_id="test", clocksource="test")
        plan = dict(host=host, variants=["baseline", "custom"], pair_nsleep=True, setting="periodic")
        with patch.object(linux_host, "CLOCK") as clock, patch.object(linux_host, "BOOT") as boot, \
                patch("subprocess.Popen") as launch:
            clock.read_text.return_value = boot.read_text.return_value = "test"
            launch.return_value.poll.return_value = launch.return_value.returncode = 0
            linux_host._batch(self.work, plan, {}, "nsleep", 2)
        commands = [call.args[0] for call in launch.call_args_list if call.args[0][0] == "bash"]
        self.assertEqual([cmd[-2:] for cmd in commands], [["periodic", "custom"], ["periodic", "baseline"]])
        for cmd in commands:
            self.assertEqual(cmd[1:3], ["trace/boot.sh", "kvm-clock"])
            self.assertEqual(cmd[4:6], ["local", "nsleep-lite"])
