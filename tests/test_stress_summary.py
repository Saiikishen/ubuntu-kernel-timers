"""Check matched stress deltas, clock filters and guest verdicts without VMs."""
import json
import unittest

from lab import stress_html, stress_summary as stress


MS = 1_000_000


def plan(profiles=("idle", "cpu"), variants=("baseline",), repeats=1):
    return dict(profiles=list(profiles), variants=list(variants), repeats=repeats, setting="default",
                host=dict(kind="wsl", release="fixture", clocksource="tsc"))


def trial(profile, delays, variant="baseline", number=1):
    rows = [dict(clock=f"CLOCK_{i // 2}", mode="REL" if i % 2 else "ABS",
                 observed_ns=value * MS, host_mono_ms_per_raw_s=1000, external="corroborated",
                 raw_lower_ns=value * MS, raw_upper_ns=value * MS + 100)
            for i, value in enumerate(delays)]
    load = None if profile == "idle" else dict(
        profile=profile, work0=2**29, work1=2**29, ready_ns=100 * MS, stop_ns=12100 * MS,
        cpu_seconds_per_second=1.98)
    return dict(profile=profile, variant=variant, round=number, load=load, local_interrupts=20,
                directory=f"{profile}/{number:02}-oneshot-{variant}",
                measurement=dict(kernel=variant, rows=rows))


class StressSummary(unittest.TestCase):
    def test_missing_inner_markers_preserve_guest_changes_only(self):
        for old in ("idle", "cpu", "both"):
            with self.subTest(legacy=old):
                idle, cpu = trial("idle", [1, 2]), trial("cpu", [3, 4])
                for boot in (idle, cpu):
                    if old in ("both", boot["profile"]):
                        boot["measurement"]["rows"][0]["raw_lower_ns"] = None
                report = stress.summarize(plan(), [idle, cpu])
                first, second = report["comparisons"][0]["pairs"]
                self.assertTrue(first["rate_ok"] and first["raw_ok"])
                self.assertFalse(first["eligible"])
                self.assertIsNone(first["raw_delta_low_ns"])
                self.assertIsNone(first["raw_delta_high_ns"])
                self.assertEqual(first["delta_ns"], 2*MS)
                self.assertTrue(second["eligible"])
                self.assertEqual(second["raw_delta_low_ns"], 2*MS - 100)
                self.assertEqual(report["summary"][1]["eligible"], 1)
                self.assertIn("Upper only", stress.markdown(report))
                self.assertEqual(stress_html.render(report).count("<td>Unavailable</td>"), 1)

    def test_signed_change_uses_matching_case_not_difference_of_medians(self):
        idle = trial("idle", [1, 20, 40, 100])
        cpu = trial("cpu", [12, 11, 39, 40])
        cpu["measurement"]["rows"].reverse()
        report = stress.summarize(plan(), [cpu, idle])
        first, second = report["summary"]
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual((first["failed"], second["failed"]), (2, 1))
        self.assertIsNone(first["median_delta_ns"])
        self.assertEqual(second["median_ns"] - first["median_ns"], -4.5 * MS)
        self.assertEqual(second["median_delta_ns"], -5 * MS)
        pair = report["comparisons"][0]["pairs"][0]
        self.assertEqual(pair["raw_delta_low_ns"], pair["delta_ns"] - 100)
        self.assertEqual(pair["raw_delta_high_ns"], pair["delta_ns"] + 100)
        self.assertEqual((second["newly_late"], second["recovered"]), (0, 1))
        self.assertEqual(json.loads(json.dumps(report)), report)

    def test_clock_and_raw_filters_do_not_change_primary_result(self):
        idle = trial("idle", [39, 41, 40, 38])
        io = trial("io", [40, 39, 40, 10])
        for boot, rates in [(idle, [995, 995, 1000, 1000]), (io, [1000, 1005, 1005, 1006])]:
            for row, rate in zip(boot["measurement"]["rows"], rates):
                row["host_mono_ms_per_raw_s"] = rate
        io["measurement"]["rows"][2]["external"] = "uncertain"
        config = plan(["idle", "io"])
        result = stress.summarize(config, [idle, io])["summary"][1]
        self.assertEqual((result["eligible"], result["eligible_delta_ns"]), (1, MS))
        self.assertEqual((result["newly_late"], result["recovered"]), (1, 1))
        self.assertEqual((result["failed"], result["marker_agreement"]), (2, 3))
        idle["measurement"]["rows"][0]["external"] = "conflict"
        report = stress.summarize(config, [idle, io])
        self.assertIsNone(report["summary"][1]["eligible_delta_ns"])
        text = stress.markdown(report)
        self.assertIn("0/4 | —", text)
        self.assertIn("1.00 GiB read + written", text)
        self.assertIn("tmpfs", text)
        self.assertIn("(io/01-oneshot-baseline/timers.tap)", text)

    def test_nearest_rank_and_separate_kernels_across_rounds(self):
        config = plan(["idle", "memory"], ["baseline", "custom"], 2)
        boots = []
        for variant, change in (("baseline", 1), ("custom", 7)):
            for n in (1, 2):
                values = range((n - 1) * 12, n * 12)
                boots.extend([trial("idle", values, variant, n),
                              trial("memory", [i + change for i in values], variant, n)])
        report = stress.summarize(config, boots[::-1])
        self.assertEqual(report["status"], "PASS")
        idle, stock, _, custom = report["summary"]
        self.assertEqual((idle["count"], idle["p95_ns"], idle["maximum_ns"]), (24, 22 * MS, 23 * MS))
        self.assertEqual((stock["median_delta_ns"], custom["median_delta_ns"]), (MS, 7 * MS))
        self.assertIn("1.00 GiB swept", stress.markdown(report))

    def test_missing_or_duplicated_matches_raise(self):
        idle = trial("idle", [1, 2])
        cpu = trial("cpu", [2, 3])
        for boots in ([idle], [idle, cpu, cpu], [idle, trial("cpu", [2])]):
            with self.assertRaises(ValueError):
                stress.summarize(plan(), boots)
        cpu["measurement"]["rows"][1]["mode"] = "ABS"
        with self.assertRaises(ValueError):
            stress.summarize(plan(), [idle, cpu])
