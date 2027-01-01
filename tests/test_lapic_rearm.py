"""Check the host LAPIC chains against the two recorded WSL clock regimes."""
import csv
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

from lab import ROOT

HERE = ROOT / "results/lapic-rearm"
SCRIPT = ROOT / "trace/analyze-rearms.py"


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


class RearmStudy(unittest.TestCase):
    def test_replay_and_chains(self):
        with tempfile.TemporaryDirectory() as temp:
            tables = Path(temp)/"tables"
            args = [sys.executable, "-B", SCRIPT, "--live", HERE/"capture", "--archive",
                    ROOT/"results/oneshot", "--separate-builds", "--out", tables]
            subprocess.run(args, check=True, capture_output=True, timeout=90)
            for name in ("summary.json", "cases.tsv", "arms.tsv", "matched.tsv"):
                self.assertEqual((tables/name).read_bytes(), (HERE/"tables"/name).read_bytes(), name)
            summary = json.loads((tables/"summary.json").read_text())
            self.assertTrue(summary["live"]["different_custom_from_archive"])
            self.assertEqual(summary["archive"]["linked_pairs"], 42)
            self.assertEqual(summary["live"]["linked_pairs"], 15)
            self.assertEqual(summary["archive"]["custom_longer_countdown"], 42)
            self.assertEqual(summary["live"]["custom_longer_countdown"], 15)
            cases = {r["case"]: r for r in read(tables/"cases.tsv")}
            self.assertEqual(len(cases), 168)
            steps = read(tables/"arms.tsv")
            self.assertEqual(len(steps), 1296)
            for key, row in cases.items():
                arms = [s for s in steps if s["case"] == key]
                if row["batch"] == "live":
                    self.assertEqual(row["external"], "corroborated")
                    self.assertEqual(row["missed"], "False")
                elif row["missed"] == "True":
                    self.assertEqual(row["external"], "uncertain")
                if row["status"] != "linked":
                    self.assertFalse(arms)
                    continue
                self.assertEqual(int(row["writes"]), 1+int(row["expired_irq"])+int(row["replacements"]))
                self.assertEqual(len(arms), int(row["writes"]))
                self.assertEqual(arms[-1]["outcome"], "final")
                self.assertEqual(arms[-1]["callback_raw_ns"], row["fire_raw_ns"])
                self.assertEqual(arms[-1]["irq_raw_ns"], row["irq_raw_ns"])
                for first, second in zip(arms, arms[1:]):
                    self.assertEqual(first["next_start_ns"], second["start_raw_ns"])
                    if first["outcome"] == "replaced":
                        self.assertFalse(first["callback_raw_ns"] or first["irq_raw_ns"])
                    else:
                        self.assertEqual(first["outcome"], "expired_irq")
                        self.assertLessEqual(int(first["callback_raw_ns"]), int(first["irq_raw_ns"]))
                        self.assertLess(int(first["irq_raw_ns"]), int(second["start_raw_ns"]))
            pairs = read(tables/"matched.tsv")
            example, = [r for r in pairs if r["custom"] == "live/01/custom/06"]
            self.assertLess(float(example["mono_ms_per_qpc_s_high"]), 991)
            self.assertGreater(float(example["raw_ms_per_qpc_s_low"]), 999)
            self.assertGreater(int(example["marker_overlap_ns"]), 600_000_000)
            view = runpy.run_path(str(ROOT/"trace/rearm-view.py"))
            self.assertEqual(view["render"](tables), (HERE/"index.html").read_text(encoding="utf-8"))

    def test_ambiguous_transitions_are_not_replacements(self):
        sys.path.insert(0, str(SCRIPT.parent))
        try:
            classify = runpy.run_path(str(SCRIPT))["classify"]
        finally:
            sys.path.pop(0)
        arm = dict(fn="KVM", deadline=100)
        host = SimpleNamespace(interpolate=lambda t: t)
        expired = [(103, 101, "KVM")]
        irq = SimpleNamespace(ns=105, detail="IRQ 0xec")
        self.assertEqual(classify(arm, dict(start=95), [], [], host), "replaced")
        self.assertEqual(classify(arm, dict(start=110), [], [], host), "unresolved")
        self.assertEqual(classify(arm, dict(start=110), expired, [irq], host), "expired_irq")
        self.assertEqual(classify(arm, dict(start=110), expired, [irq, irq], host), "unresolved")
        self.assertEqual(classify(arm, dict(start=110), expired, [], host), "unresolved")
        irq.detail += " [reinjected]"
        self.assertEqual(classify(arm, dict(start=110), expired, [irq], host), "unresolved")
