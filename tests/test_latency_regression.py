"""Controlled paired measurements exercise the screening rules independently of WSL load."""
import tempfile
import unittest
from pathlib import Path

from lab import BOUND_NS, latency_regression as detector, regression


MS = 1_000_000


def capture(deltas=(0, 0, 0), stock_ms=1):
    # Synthetic waits with point RAW bounds and a stable host. Only clock 0 changes.
    plan = dict(variants=["baseline", "custom"], workloads=["oneshot"], repeats=len(deltas),
                host=dict(kind="wsl", release="fixture"), setting="default")
    trials = []
    for n, delta in enumerate(deltas, 1):
        for variant in plan["variants"]:
            rows = []
            for i in range(12):
                observed = stock_ms * MS + (delta if not i and variant == "custom" else 0)
                start = (100 * n + i * 2) * 1_000_000_000
                rows.append(dict(clock=f"clock_{i}", mode="ABSTIME", observed_ns=observed,
                                 start_raw_ns=start, end_raw_ns=start + 1_000_000_000 + observed,
                                 start_raw_latest_ns=start, end_raw_earliest_ns=start + 1_000_000_000 + observed,
                                 verdict="FAILED" if observed >= BOUND_NS else "OK",
                                 external="corroborated", raw_lower_ns=observed, raw_upper_ns=observed,
                                 host_mono_ms_per_raw_s=1000))
            trials.append(dict(directory=f"{n:02}-oneshot-{variant}", variant=variant, workload="oneshot",
                               measurement=dict(kernel=variant, rows=rows), inputs=dict(kernel_sha256=variant)))
    return dict(plan=plan, trials=trials)


class LatencyRegression(unittest.TestCase):
    def test_same_release_report_distinguishes_images_by_hash(self):
        data = capture([41 * MS] * 3)
        for trial in data["trials"]:
            trial["measurement"]["kernel"] = "6.8.12-timerlab"
            trial["inputs"]["kernel_sha256"] = ("a" if trial["variant"] == "baseline" else "b") * 64
        with tempfile.TemporaryDirectory() as tmp:
            regression.write(Path(tmp), detector.evaluate(data))
            report = (Path(tmp) / "report.md").read_text(encoding="utf-8")
        for label, digest in (("Baseline", "a" * 64), ("Candidate", "b" * 64)):
            self.assertIn(f"{label} `6.8.12-timerlab` (image SHA-256 `{digest}`)", report)
        self.assertNotIn("stock", report.lower())
        self.assertNotIn("custom", report.lower())

    def test_two_thirds_match_by_key_even_if_trials_or_rows_reordered(self):
        dataset = capture([10 * MS, 11 * MS, 0])
        dataset["trials"][1]["measurement"]["rows"].reverse()
        dataset["trials"].reverse()
        result = detector.evaluate(dataset)
        self.assertEqual(result["status"], "REGRESSION")
        self.assertEqual(result["counts"], {"regression": 1, "unchanged": 11,
                                             "improvement": 0, "inconclusive": 0})
        case = result["cases"][0]
        self.assertEqual(case["median_delta_ns"], 10 * MS)
        self.assertEqual(case["votes"], {"regression": 2, "unchanged": 1})
        self.assertEqual(detector.evaluate(dataset, 12)["status"], "NO_REGRESSION")
        self.assertEqual(detector.evaluate(capture([10 * MS] * 2 + [0, 0]))["status"], "INCONCLUSIVE")

    def test_limit_crossing_and_recovery_below_delta(self):
        new = detector.evaluate(capture([MS] * 3, 39))
        self.assertEqual(new["status"], "REGRESSION")
        self.assertEqual(new["measurements"]["newly_late"], 3)
        recovered = detector.evaluate(capture([-MS] * 3, 40))
        self.assertEqual(recovered["status"], "NO_REGRESSION")
        self.assertEqual(recovered["measurements"]["recovered"], 3)
        self.assertEqual(recovered["counts"]["improvement"], 1)
        self.assertEqual(detector.evaluate(capture([0] * 3, 44))["status"], "NO_REGRESSION")

    def test_insufficient_rounds_and_single_spike_do_not_trigger_regression(self):
        for n in (1, 2):
            self.assertEqual(detector.evaluate(capture([70 * MS] * n))["status"], "INCONCLUSIVE")
        result = detector.evaluate(capture([70 * MS, 0, 0]))
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertEqual(result["measurements"]["newly_late"], 1)

    def test_two_ms_default_detects_repeated_shift_below_deadline(self):
        data = capture([3 * MS] * 3, 2)
        for trial in data["trials"]:
            # 2.3 vs 5.3 ms, with 0.1 ms uncertainty on each side.
            row = trial["measurement"]["rows"][0]
            row["observed_ns"] += 300_000
            row["raw_lower_ns"] += 200_000
            row["raw_upper_ns"] += 400_000
            row["end_raw_earliest_ns"] += 200_000
            row["end_raw_ns"] += 400_000
        result = detector.evaluate(data)
        self.assertEqual(result["policy"]["delta_ms"], 2)
        self.assertEqual(result["status"], "REGRESSION")
        self.assertEqual(result["measurements"]["newly_late"], 0)
        self.assertEqual(result["cases"][0]["votes"], {"regression": 3})
        self.assertEqual(detector.evaluate(data, 10)["status"], "NO_REGRESSION")
        self.assertEqual(detector.evaluate(data, 3)["status"], "INCONCLUSIVE")
        self.assertEqual(detector.evaluate(capture([2 * MS] * 3))["status"], "REGRESSION")
        self.assertEqual(detector.evaluate(capture([2 * MS - 1] * 3))["status"], "NO_REGRESSION")

    def test_slowdown_and_new_miss_cannot_be_outvoted_by_other_results(self):
        for deltas in ([3, -4, -4], [0, 3, 0], [31, -4, -4]):
            with self.subTest(deltas=deltas):
                result = detector.evaluate(capture([d * MS for d in deltas], 10))
                self.assertEqual(result["status"], "INCONCLUSIVE")
        data = capture([41 * MS, 0, 0])
        data["trials"][1]["measurement"]["rows"][0]["host_mono_ms_per_raw_s"] = 916.7
        result = detector.evaluate(data)
        self.assertEqual(result["cases"][0]["votes"], {"unchanged": 2})
        self.assertEqual(result["status"], "INCONCLUSIVE")

    def test_missing_inner_bounds_do_not_vote_even_for_two_passes(self):
        data = capture()
        for trial in data["trials"]:
            trial["measurement"]["rows"][0].update(raw_lower_ns=None, start_raw_latest_ns=None,
                                                   end_raw_earliest_ns=None)
        result = detector.evaluate(data)
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertEqual(result["measurements"]["excluded_by_reason"], {"missing_inner_markers": 3})
        for pair in result["cases"][0]["pairs"]:
            self.assertIsNone(pair["raw_lower_delta_ns"])
            self.assertIsNone(pair["raw_upper_delta_ns"])
            self.assertIsNone(pair["overlap_ns"])

    def test_evidence_exclusions_cannot_reduce_denominator(self):
        for reason, change in [
            ("host_clock", dict(host_mono_ms_per_raw_s=917)),
            ("no_overlap", dict(start_raw_latest_ns=10**15, end_raw_earliest_ns=10**15 + 10**9)),
            ("raw_verdict", dict(external="uncertain")),
            ("raw_delta", dict(raw_lower_ns=2 * MS)),
        ]:
            with self.subTest(reason=reason):
                data = capture([10 * MS] * 3)
                for t in data["trials"][1:4:2]:
                    t["measurement"]["rows"][0].update(change)
                result = detector.evaluate(data)
                self.assertEqual(result["status"], "INCONCLUSIVE")
                self.assertEqual(result["measurements"]["excluded_by_reason"][reason], 2)
                self.assertEqual(result["cases"][0]["votes"], {"regression": 1})
        data = capture([10 * MS] * 3)
        for t in data["trials"]:
            t["measurement"]["rows"][0]["host_mono_ms_per_raw_s"] = 997 if t["variant"] == "custom" else 1003
        self.assertEqual(detector.evaluate(data, 10)["measurements"]["excluded_by_reason"], {"rate_mismatch": 3})

    def test_incomplete_and_duplicate_inputs_raise(self):
        for edit in ("missing", "duplicate", "kernel", "clock"):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                data = capture()
                last = data["trials"][-1]
                if edit == "missing":
                    data["trials"].pop()
                elif edit == "duplicate":
                    data["trials"].append(last)
                elif edit == "kernel":
                    last["measurement"]["kernel"] = "unexpected"
                else:
                    last["measurement"]["rows"][0]["clock"] = "mismatch"
                detector.evaluate(data)
