"""Stress command, evidence validation, worker boundaries and report rendering."""
from contextlib import redirect_stdout
import io
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import timerlab
from lab import ROOT, linux_host, stress, stress_html, stress_summary


class StressCommand(unittest.TestCase):
    def test_default_order_balances_position_and_predecessor(self):
        profiles = ["idle", "cpu", "memory", "io"]
        sequence = stress.orders(profiles, 4)
        for column in zip(*sequence):
            self.assertCountEqual(column, profiles)
        transitions = [pair for row in sequence for pair in zip(row, row[1:])]
        self.assertCountEqual(transitions, itertools.permutations(profiles, 2))
        self.assertEqual(stress.orders(["idle", "io"], 3),
                         [["idle", "io"], ["io", "idle"], ["idle", "io"]])

    def test_check_only_and_invalid_requests(self):
        def main(*flags):
            with patch.object(sys, "argv", ["timerlab.py", "stress", *flags]), \
                    patch.object(sys, "platform", "linux"), patch.object(sys, "stderr", io.StringIO()):
                return timerlab.main()

        with patch.object(linux_host, "preflight") as check:
            self.assertEqual(main("--check", "--compare"), 0)
            args = check.call_args.args[0]
            self.assertEqual((args.repeat, args.profiles, args.workload), (4, ["cpu", "memory", "io"], "oneshot"))
            self.assertTrue(check.call_args.kwargs["stress"])
            for flags in [("--profiles", "cpu", "cpu"), ("--profiles", "idle"), ("--repeat", "0"),
                          ("--distro", "Ubuntu"), ("--custom-kernel", "/tmp/bzImage"),
                          ("--compare", "--custom-kernel", "relative"), ("--fail-on-regression",)]:
                with self.subTest(flags=flags), self.assertRaises(SystemExit) as exc:
                    main(*flags)
                self.assertEqual(exc.exception.code, 2)
            self.assertEqual(check.call_count, 1)

    def test_windows_passes_flags_without_launching_a_shell(self):
        args = timerlab.parser().parse_args(["stress", "--compare", "--distro", "Ubuntu", "--repeat", "2",
                                             "--profiles", "cpu", "io", "--periodic", "--fail-on-test",
                                             "--custom-kernel", "/my lab/bzImage"])
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            out = Path(temp) / "run folder"
            with self.assertRaisesRegex(ValueError, "allow-wsl"):
                stress.from_windows(args, out)
            args.allow_wsl = True
            with patch.object(subprocess, "check_output", return_value="tester\n"), \
                    patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1)) as start, \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(stress.from_windows(args, out), 2)
                command = start.call_args.args[0]
                self.assertEqual(command[:3], ["wsl.exe", "-d", "Ubuntu"])
                self.assertEqual(command[command.index("-G"):command.index("-G")+3], ["-G", "kvm", "--"])
                child = timerlab.parser().parse_args(command[command.index("stress"):])
                self.assertEqual(child.custom_kernel, "/my lab/bzImage")
                self.assertTrue(child.compare and child.periodic and child.allow_wsl)
                self.assertEqual(child.output, out.relative_to(ROOT))
                self.assertEqual(child.profiles, ["cpu", "io"])
                def failing_run(command, **kwargs):
                    out.mkdir()
                    (out / "report.json").write_text('{"status":"FAIL"}')
                    return subprocess.CompletedProcess(command, 1)

                start.side_effect = failing_run
                self.assertEqual(stress.from_windows(args, out), 1)
                with self.assertRaisesRegex(ValueError, "already exists"):
                    stress.from_windows(args, out)

    def test_no_completion_mark_if_batch_fails(self):
        args = timerlab.parser().parse_args(["stress", "--profiles", "memory", "--repeat", "1"])
        plan = {"repeats": 1, "host": {"boot_id": "test"}}
        with tempfile.TemporaryDirectory() as root, patch.object(
            linux_host, "preflight", return_value=(plan, {})
        ), patch.object(linux_host, "_batch", side_effect=[None, RuntimeError("VM failure")]) as batch:
            out = Path(root)
            with self.assertRaisesRegex(RuntimeError, "VM failure"):
                stress.capture(args, out)
            self.assertEqual([c.kwargs["profile"] for c in batch.call_args_list], ["idle", "memory"])
            self.assertFalse((out / "capture-complete.txt").exists())
            self.assertFalse((out / "report.md").exists())

    def test_insufficient_work_or_coverage_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            window, stats = folder / "stress-window.txt", folder / "stress-work.txt"
            window.write_text("cpu 6.00 66.00")
            values = dict(profile="cpu", workers=2, start_ns=4200000000, ready_ns=4800000000,
                          stop_ns=66100000000, work0=65536, work1=131072, cpu_ns=110000000000)

            def write(**change):
                stats.write_text("\n".join(f"{k}={v}" for k, v in {**values, **change}.items()))

            write()
            self.assertAlmostEqual(stress._load(folder, "cpu")["cpu_seconds_per_second"], 110 / 61.3)
            for change in [dict(profile="memory"), dict(workers=1), dict(work0=0), dict(work1=1),
                           dict(ready_ns=6100000000), dict(stop_ns=65000000000), dict(cpu_ns=0)]:
                write(**change)
                with self.subTest(change=change), self.assertRaises(ValueError):
                    stress._load(folder, "cpu")
            write()
            for line in ["cpu 6.00 7.00", "cpu missing", "io 6.00 66.00", "idle 6.00 66.00"]:
                window.write_text(line)
                with self.assertRaises(ValueError):
                    stress._load(folder, line.split()[0] if line.startswith("idle") else "cpu")

    def test_cli_gates_real_report_and_escapes_labels(self):
        waits = dict(clock="CLOCK_REALTIME", mode="ABSTIME", host_mono_ms_per_raw_s=1000,
                     external="corroborated", raw_lower_ns=0, raw_upper_ns=100)
        plan = dict(variants=["baseline"], profiles=["idle", "cpu"], repeats=1, setting="default",
                    host=dict(kind="wsl", clocksource="tsc", release="test"))
        trials = [dict(round=1, variant="baseline", profile=p, local_interrupts=10, directory=p,
                       load=None if i == 0 else dict(cpu_seconds_per_second=1.99),
                       measurement=dict(kernel="<script>alert(1)</script>", rows=[dict(waits, observed_ns=i*40000000)]))
                  for i, p in enumerate(plan["profiles"])]
        report = stress_summary.summarize(plan, trials)
        html = stress_html.render(report)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("40.000", html)
        self.assertIn("<details>", html)
        self.assertIn("95th percentile", html)
        self.assertNotIn("https://", html)
        with tempfile.TemporaryDirectory(dir=ROOT) as root:
            def fake(out):
                (out / "report.md").write_text("Stress")
                (out / "report.json").write_text(json.dumps(report))
                return report
            for flag, code in [(True, 1), (False, 0)]:
                argv = ["timerlab.py", "stress", "--output", str(Path(root) / str(code))]
                if flag:
                    argv.append("--fail-on-test")
                with patch.object(sys, "platform", "linux"), patch.object(sys, "argv", argv), \
                        patch.object(stress, "capture"), patch.object(stress, "analyze", side_effect=fake), \
                        redirect_stdout(io.StringIO()):
                    self.assertEqual(timerlab.main(), code)
