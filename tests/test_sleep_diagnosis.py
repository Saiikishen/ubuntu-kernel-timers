"""Check that failing groups, corroboration and clock-rate evidence stay separate."""
import csv
from pathlib import Path
import tempfile
import unittest

from lab import BOUND_NS, ROOT
from lab.sleep_diagnosis import diagnose, markdown


class SleepDiagnosis(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.trial = Path(tmp.name)
        self.marker = dict(clock="CLOCK_MONOTONIC", mode="relative", length_ns=1_000_000_000,
                           upstream_mean_late_ns=50_000_000, guest_inner_mean_excess_ns=49_500_000,
                           raw_marker_mean_excess_low_ns=49_999_000,
                           raw_marker_mean_excess_high_ns=50_001_000, windows_receipt_mean_excess_ns=50_200_000)
        self.summary = dict(clock="CLOCK_MONOTONIC", mode="relative", host_timers=10, total=10,
                            reconstructed_original_ns=50_000_000)
        # Invert the translation: 50 + 991 - 1 - 1,000 = 40 ms of stretch.
        self.timers = [dict(clock="CLOCK_MONOTONIC", mode="relative", iteration=i,
                            predicted_from_host_deadline_ns=50_000_000, guest_request_interval_ns=991_000_000,
                            estimated_guest_clockevent_minus_sleep_deadline_ns=1_000_000,
                            programmed_host_mono_interval_est_ns=1_000_000_000) for i in range(1, 11)]

    def result(self):
        for name, rows in [("clock-groups", [self.marker]), ("countdown-groups", [self.summary]),
                           ("tick-countdowns", self.timers)]:
            with (self.trial / f"nsleep-{name}.tsv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]), delimiter="\t")
                writer.writeheader()
                writer.writerows(rows)
        return diagnose(self.trial)

    def test_real_simultaneous_groups(self):
        report = diagnose(ROOT / "results/v1-live/guest")
        self.assertEqual(report["failed_groups"], 6)
        self.assertEqual(report["externally_corroborated"], 3)
        self.assertEqual(report["clock_stretch_supported"], 0)
        self.assertEqual(report["groups"][0]["estimated_stretch_ns"], 64_620_839)
        self.assertIn("57.365420", " ".join(markdown(report)))
        self.assertTrue(all(g["observed_residual_ns"] < 0 for g in report["groups"]))
        self.assertIn("negative residual", " ".join(markdown(report)))

    def test_at_limit_is_not_a_failure(self):
        self.marker["upstream_mean_late_ns"] = BOUND_NS
        report = self.result()
        self.assertEqual(report["groups"], [])
        self.assertIn("No measured sleep group", markdown(report)[0])

    def test_short_sleep_never_borrows_one_second_countdowns(self):
        self.marker["length_ns"] = 10_000_000
        report = self.result()
        self.assertEqual(report["externally_corroborated"], 1)
        self.assertEqual(report["inconclusive"], 1)
        self.assertIsNone(report["groups"][0]["estimated_stretch_ns"])

    def test_external_evidence_must_be_unambiguous(self):
        for low, high, windows, expected in [(39, 41, 42, "uncertain"), (41, 42, 40, "conflict"),
                                             (39, 40, 41, "uncertain"), (39, 40, 40, "uncertain")]:
            with self.subTest(expected=expected):
                self.marker.update(raw_marker_mean_excess_low_ns=low * 1_000_000,
                                   raw_marker_mean_excess_high_ns=high * 1_000_000,
                                   windows_receipt_mean_excess_ns=windows * 1_000_000)
                report = self.result()
                self.assertEqual(report["groups"][0]["external"], expected)
                self.assertEqual(report["inconclusive"], 1)

    def test_negative_observed_or_modeled_residual_is_inconclusive(self):
        for timer in self.timers:
            timer["programmed_host_mono_interval_est_ns"] -= 10_000_000
        zero = self.result()["groups"][0]
        self.assertEqual(zero["diagnosis"], "host_clock_stretch")
        self.assertEqual(zero["observed_residual_ns"], 0)
        for row, field, key in ((self.marker, "upstream_mean_late_ns", "observed_residual_ns"),
                                (self.summary, "reconstructed_original_ns", "modeled_residual_ns")):
            with self.subTest(key=key):
                row[field] -= 1
                result = self.result()["groups"][0]
                self.assertEqual(result["diagnosis"], "inconclusive")
                self.assertEqual(result[key], -1)
                row[field] += 1

    def test_probe_only_failure_and_outer_markers_are_inconclusive(self):
        self.marker["guest_inner_mean_excess_ns"] = BOUND_NS
        self.assertEqual(self.result()["inconclusive"], 1)
        for row in (self.marker, self.summary, *self.timers):
            row["mode"] = "absolute"
        result = self.result()["groups"][0]
        self.assertEqual(result["diagnosis"], "inconclusive")
        self.assertIsNone(result["raw_lower_ns"])
        self.assertEqual(result["external"], "uncertain")

    def test_partial_or_duplicate_timers_are_inconclusive(self):
        self.timers[-1]["iteration"] = 9
        self.assertEqual(self.result()["inconclusive"], 1)
        self.timers.pop()
        self.summary.update(host_timers=9, reconstructed_original_ns=None)
        self.assertEqual(self.result()["inconclusive"], 1)

    def test_countdown_must_explain_the_threshold_crossing(self):
        self.assertEqual(self.result()["groups"][0]["estimated_stretch_ns"], 40_000_000)
        self.summary["reconstructed_original_ns"] = BOUND_NS
        self.assertEqual(self.result()["inconclusive"], 1)
        self.summary["reconstructed_original_ns"] = 50_000_000
        for timer in self.timers:
            timer["programmed_host_mono_interval_est_ns"] = 1_030_000_001
        report = self.result()
        self.assertEqual(report["groups"][0]["estimated_stretch_ns"], 9_999_999)
        self.assertEqual(report["inconclusive"], 1)
        self.assertIn("threshold crossing", " ".join(markdown(report)))
