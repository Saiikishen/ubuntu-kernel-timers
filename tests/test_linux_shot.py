"""Exercise the unprivileged Linux reader with known WSL captures as fixtures."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from lab import ROOT, rows
from lab.linux_shot import analyze
from lab.linux_trace import load


ARCHIVE = ROOT / "results/oneshot"


class LinuxOneShot(unittest.TestCase):
    def copy_trial(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return shutil.copytree(ARCHIVE / "07/custom", Path(temp.name) / "guest")

    def test_all_marked_boot_summaries_without_kvm_or_tick_writer(self):
        for boot in rows(ARCHIVE / "boots.tsv"):
            with self.subTest(pair=boot["pair"], guest=boot["guest"]):
                result = analyze(ARCHIVE / boot["pair"] / boot["guest"])
                self.assertEqual(result["kernel"], boot["kernel"])
                self.assertEqual(result["cases"], 12)
                self.assertEqual(result["failed"], int(boot["failed"]))
                self.assertEqual(result["externally_corroborated"], result["failed"])
                self.assertEqual(result["marker_agreement"], 12)
                self.assertEqual(result["setting"] == "periodic", boot["treatment"] == "periodic")
                self.assertEqual(round(result["median_ns"] / 1e6, 3), float(boot["median_late_ms"]))
                self.assertEqual(round(result["maximum_ns"] / 1e6, 3), float(boot["max_late_ms"]))
                self.assertEqual(result["median_host_rate"], float(boot["median_host_rate"]))
                self.assertEqual(len(result["rows"]), 12)
                self.assertEqual(json.loads(json.dumps(result)), result)

    def test_marker_overlap_with_limit_is_uncertain_and_equality_fails(self):
        trial = self.copy_trial()
        raw = trial / "qemu-raw.tsv"
        lines = raw.read_text().splitlines()
        _, start_lo, start_hi = lines[2].split("\t")
        _, _, end_hi = lines[3].split("\t")
        threshold = int(start_hi) + 1_040_000_000
        for offset, external, count in [(0, "corroborated", 12), (-1, "uncertain", 11)]:
            lines[3] = f"E\t{threshold + offset}\t{end_hi}"
            raw.write_text("\n".join(lines))
            result = analyze(trial)
            self.assertEqual(result["failed"], 12)
            self.assertEqual(result["externally_corroborated"], count)
            self.assertEqual(result["rows"][0]["external"], external)
        lines[3] = f"E\t{int(start_lo) + 1_000_000_000}\t{int(start_lo) + 1_000_000_100}"
        raw.write_text("\n".join(lines))
        self.assertEqual(analyze(trial)["rows"][0]["external"], "conflict")

    def test_malformed_guest_or_clock_capture_fails(self):
        trial = self.copy_trial()
        for name, content in [("port.bin", "PSED"), ("test-exit.txt", "0"),
                              ("kernel-cmdline.txt", "nohz=invalid"), ("clocksource-after.txt", "hpet"),
                              ("probe.sha256", "bad")]:
            target = trial / name
            original = target.read_bytes()
            with self.subTest(name=name), self.assertRaises(ValueError):
                target.write_text(content)
                analyze(trial)
            target.write_bytes(original)
        samples = trial / "host-clock-pairs.tsv"
        lines = samples.read_text().splitlines()
        samples.write_text("\n".join(lines[:8]))
        with self.assertRaisesRegex(ValueError, "do not cover"):
            analyze(trial)
        lines[1] = lines[1].rsplit("\t", 1)[0] + "\t0"
        samples.write_text("\n".join(lines))
        with self.assertRaisesRegex(ValueError, "invalid Linux host tick sample"):
            analyze(trial)

    def test_concurrent_analyzer_imports_restore_module_search_path(self):
        load.cache_clear()
        before = list(sys.path)
        with ThreadPoolExecutor(max_workers=2) as pool:
            sleep, shots = pool.map(load, ["analyze-nsleep-clocks.py", "analyze-oneshot.py"])
        self.assertEqual(sys.path, before)
        self.assertIn("HostClocks", sleep)
        self.assertIn("read_shots", shots)
        with self.assertRaises(ValueError):
            load("../results/analyze-oneshot.py")
