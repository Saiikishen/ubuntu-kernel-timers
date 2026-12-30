"""Replay recorded nsleep-lite data using only the Linux-side inputs."""
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from lab import BOUND_NS, ROOT, rows
from lab.linux_sleep import analyze, _detail


class LinuxSleep(unittest.TestCase):
    def trial(self, name="default"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        source = ROOT / "results/tick-nsleep/controls" / name
        for member in ("runner-exit.txt", "kernel-release.txt", "boot-id.txt", "clocksource.txt",
                       "clocksource-after.txt", "nsleep-samples.tsv", "nsleep-groups.tsv",
                       "nsleep-output.tap", "nsleep-status.txt", "timers.tap", "port.bin",
                       "qemu-raw.tsv", "host-clock-pairs.tsv", "probe.sha256", "kernel-cmdline.txt"):
            shutil.copyfile(source / member, path / member)
        return path

    def test_raw_corroboration_without_windows_or_privileged_probes(self):
        path = self.trial()
        tables = path / "tables"
        tables.mkdir()
        result = analyze(path, table_dir=tables)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["setting"], "default")
        self.assertEqual(result["groups"], 55)
        self.assertEqual(result["one_second_groups"], 7)
        self.assertEqual(result["one_second_failed"], 6)
        self.assertEqual(result["failed_groups"], 6)
        self.assertEqual(result["externally_corroborated"], 5)
        absolute = next(g for g in result["details"] if g["mode"] == "absolute" and g["verdict"] == "FAIL")
        self.assertEqual(absolute["external"], "uncertain")
        self.assertIsNone(absolute["raw_lower_ns"])
        for group in result["details"]:
            if group["verdict"] == "FAIL":
                self.assertEqual(len(group["call_excess_ns"]), 10)
                self.assertEqual(sum(group["call_excess_ns"]) // 10, group["inner_mean_ns"])
                self.assertEqual(group["above_limit"], sum(n > BOUND_NS for n in group["call_excess_ns"]))
        self.assertEqual(result["clock_verdicts"]["CLOCK_MONOTONIC_RAW"], "SKIP")
        self.assertEqual(result["maximum_ns"], 77_147_137)
        self.assertAlmostEqual(result["host_mono_ms_per_raw_s"], 916.667, places=3)
        self.assertEqual(result["sampled_tick_us"], [9167, 10016])
        actual = rows(tables / "nsleep-clock-groups.tsv")
        reference = rows(ROOT / "results/tick-nsleep/controls/default/nsleep-clock-groups.tsv")
        self.assertEqual(actual, reference)
        self.assertEqual(len(result["details"]), len(actual))
        self.assertEqual(len(rows(tables / "nsleep-clock-samples.tsv")), len(rows(path / "nsleep-samples.tsv")))

    def test_pass_despite_slow_host_even_without_timex(self):
        path = self.trial("periodic")
        stream = path / "host-clock-pairs.tsv"
        lines = ["\t".join(line.split("\t")[:3]) for line in stream.read_text().splitlines()]
        stream.write_text("\n".join(lines) + "\n")
        result = analyze(path)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["setting"], "periodic")
        self.assertEqual(result["failed_groups"], 0)
        self.assertEqual(result["groups"], 60)
        self.assertEqual(result["one_second_groups"], 12)
        self.assertEqual(result["maximum_ns"], 542_182)
        self.assertAlmostEqual(result["host_mono_ms_per_raw_s"], 916.667, places=3)
        self.assertEqual(result["sampled_tick_us"], [])
        self.assertFalse((path / "nsleep-clock-groups.tsv").exists())
        self.assertFalse((path / "nsleep-clock-samples.tsv").exists())

    def test_only_relative_failures_can_include_marker_cost(self):
        from lab.linux_trace import load
        reader = load("analyze-nsleep-clocks.py")
        original = reader["read_samples"]

        def with_slow_markers(path, host):
            measured = original(path, host)
            for s in measured:
                if s["length_ns"] == 10**9 and s["mode"] == "relative":
                    s["guest_s_marker_cost_ns"] = 30_000_000
                    s["clock_end_ns"] -= 25_000_000
                    s["guest_clock_excess_ns"] -= 25_000_000
            return measured

        with patch.dict(reader, read_samples=with_slow_markers):
            cases = analyze(self.trial())["details"]
        relative = next(g for g in cases if g["clock"] == "CLOCK_MONOTONIC" and g["verdict"] == "FAIL")
        self.assertTrue(relative["marker_sensitive"])
        self.assertEqual(relative["assessment"], "INCONCLUSIVE")
        self.assertEqual(relative["external"], "uncertain")
        self.assertTrue(all("marker_sensitive" not in g for g in cases if g["mode"] == "absolute"))

    def test_guest_inputs_must_match_linux_protocol(self):
        path = self.trial()
        for name, invalid in (("runner-exit.txt", "1"), ("kernel-cmdline.txt", "nohz=invalid"),
                              ("clocksource-after.txt", "hpet"), ("probe.sha256", "bad")):
            member = path / name
            original = member.read_bytes()
            member.write_text(invalid)
            with self.subTest(name=name), self.assertRaises(ValueError):
                analyze(path)
            member.write_bytes(original)

    def test_tap_totals_and_program_exit_are_required(self):
        path = self.trial()
        tap = path / "nsleep-output.tap"
        tap.write_text(tap.read_text().replace("fail:6", "fail:0"))
        with self.assertRaisesRegex(ValueError, "TAP copies"):
            analyze(path)
        shutil.copyfile(tap, path / "timers.tap")
        with self.assertRaisesRegex(ValueError, "TAP plan or totals"):
            analyze(path)
        (path / "nsleep-status.txt").write_text("0")
        with self.assertRaisesRegex(ValueError, "program exit"):
            analyze(path)
        self.assertFalse((path / "nsleep-clock-groups.tsv").exists())

    def test_incomplete_markers_and_clocks_are_rejected(self):
        for name in ("qemu-raw.tsv", "host-clock-pairs.tsv", "port.bin"):
            with self.subTest(name=name):
                path = self.trial()
                member = path / name
                data = member.read_bytes()
                member.write_bytes(data[:len(data) // 2])
                with self.assertRaises(ValueError):
                    analyze(path)
                self.assertFalse((path / "nsleep-clock-samples.tsv").exists())

    def test_raw_bounds_at_strict_limit(self):
        case = dict(clock="CLOCK_REALTIME", mode="absolute", length_ns=10**9,
                    upstream_mean_late_ns=BOUND_NS+1, verdict="FAIL",
                    raw_marker_mean_excess_low_ns=BOUND_NS,
                    raw_marker_mean_excess_high_ns=BOUND_NS+2,
                    raw_marker_mean_excess_ns=BOUND_NS+1, mono_marker_mean_excess_est_ns=0)
        self.assertEqual(_detail(case)["external"], "uncertain")
        case.update(raw_marker_mean_excess_high_ns=BOUND_NS, raw_marker_mean_excess_ns=BOUND_NS)
        self.assertEqual(_detail(case)["external"], "conflict")
        case.update(upstream_mean_late_ns=BOUND_NS, verdict="PASS")
        self.assertEqual(_detail(case)["external"], "corroborated")
        case.update(mode="relative")
        self.assertIsNone(_detail(case)["raw_upper_ns"])
        self.assertEqual(_detail(case)["external"], "uncertain")
        case.update(raw_marker_mean_excess_low_ns=BOUND_NS+1,
                    raw_marker_mean_excess_high_ns=BOUND_NS+2)
        self.assertEqual(_detail(case)["external"], "conflict")
        case.update(upstream_mean_late_ns=BOUND_NS+1, verdict="FAIL")
        self.assertEqual(_detail(case)["external"], "corroborated")
