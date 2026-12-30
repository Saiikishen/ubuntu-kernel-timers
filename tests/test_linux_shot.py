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
                self.assertEqual(result["externally_corroborated"], 0)
                self.assertEqual(result["marker_agreement"], 12 - result["failed"])
                self.assertTrue(all(r["raw_lower_ns"] is None for r in result["rows"]))
                self.assertEqual(result["setting"] == "periodic", boot["treatment"] == "periodic")
                self.assertEqual(round(result["median_ns"] / 1e6, 3), float(boot["median_late_ms"]))
                self.assertEqual(round(result["maximum_ns"] / 1e6, 3), float(boot["max_late_ms"]))
                self.assertEqual(result["median_host_rate"], float(boot["median_host_rate"]))
                self.assertEqual(len(result["rows"]), 12)
                self.assertEqual(json.loads(json.dumps(result)), result)

    def add_inner_marks(self, trial):
        raw = trial / "qemu-raw.tsv"
        original = raw.read_text().splitlines()
        lines = original[:2]
        for start, end in zip(original[2:-1:2], original[3:-1:2], strict=True):
            start_ns = int(start.split("\t")[2])
            end_ns = int(end.split("\t")[1])
            lines.extend([start, f"s\t{start_ns+10}\t{start_ns+100}",
                          f"e\t{end_ns-100}\t{end_ns-10}", end])
        lines.append(original[-1])
        (trial / "port.bin").write_bytes(b"P" + b"SseE"*12 + b"D")
        raw.write_text("\n".join(lines))
        return lines

    def test_marker_overlap_with_limit_is_uncertain_and_equality_fails(self):
        trial = self.copy_trial()
        raw = trial / "qemu-raw.tsv"
        lines = self.add_inner_marks(trial)
        _, start_lo, _ = lines[2].split("\t")
        _, _, start_hi = lines[3].split("\t")
        _, _, end_hi = lines[4].split("\t")
        threshold = int(start_hi) + 1_040_000_000
        # Preemption between the last guest read and E can stretch the
        # outside interval by tens of ms without establishing a late timer.
        for offset, external, count in [(0, "corroborated", 12), (-1, "uncertain", 11),
                                        (-39_000_000, "uncertain", 11)]:
            inner_end = threshold + offset
            lines[4] = f"e\t{inner_end}\t{min(inner_end+100, int(end_hi))}"
            raw.write_text("\n".join(lines))
            result = analyze(trial)
            self.assertEqual(result["failed"], 12)
            self.assertEqual(result["externally_corroborated"], count)
            first = result["rows"][0]
            self.assertEqual(first["external"], external)
            self.assertEqual(first["start_raw_latest_ns"], int(start_hi))
            self.assertEqual(first["end_raw_earliest_ns"], threshold + offset)
            self.assertEqual(first["raw_lower_ns"], 40_000_000 + offset)
            self.assertEqual(first["raw_upper_ns"], int(lines[5].split("\t")[2]) - int(start_lo) - 10**9)
        outer_limit = int(start_lo) + 1_040_000_000
        lines[4] = f"e\t{outer_limit - 10000}\t{outer_limit - 9000}"
        lines[5] = f"E\t{outer_limit - 8000}\t{outer_limit - 1}"
        raw.write_text("\n".join(lines))
        self.assertEqual(analyze(trial)["rows"][0]["external"], "conflict")

    def test_incomplete_or_reordered_inner_marks_fail_closed(self):
        trial = self.copy_trial()
        lines = self.add_inner_marks(trial)
        for broken in (lines[:3]+lines[4:], lines[:3]+lines[3:5][::-1]+lines[5:],
                       lines[:3]+[lines[3].replace("s", "e")]+lines[4:]):
            (trial / "qemu-raw.tsv").write_text("\n".join(broken))
            (trial / "port.bin").write_bytes("".join(l[0] for l in broken[1:]).encode())
            with self.assertRaisesRegex(ValueError, "marker sequence"):
                analyze(trial)
        lines[4] = "e\t1\t2"
        (trial / "qemu-raw.tsv").write_text("\n".join(lines))
        (trial / "port.bin").write_bytes(b"P" + b"SseE"*12 + b"D")
        with self.assertRaisesRegex(ValueError, "timestamp order"):
            analyze(trial)

    def test_one_shot_only_requires_explicit_guest_flag_and_no_periodic_cases(self):
        trial = self.copy_trial()
        cmd = trial / "kernel-cmdline.txt"
        original = cmd.read_text().strip()
        cmd.write_text(original + " lab.shots=only")
        with self.assertRaisesRegex(ValueError, "unexpected periodic"):
            analyze(trial)
        tap = trial / "timers.tap"
        tap.write_text("\n".join(s for s in tap.read_text().splitlines() if "PERIODIC" not in s))
        self.assertEqual(analyze(trial)["cases"], 12)
        cmd.write_text(original)
        with self.assertRaisesRegex(ValueError, "full one-second"):
            analyze(trial)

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
