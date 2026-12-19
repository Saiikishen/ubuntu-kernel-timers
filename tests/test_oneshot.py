"""Offline checks for paired one-shot measurements, including abstentions."""
from contextlib import redirect_stdout
import csv
import io
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / "results/oneshot"


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def analyze(path):
    return subprocess.run([sys.executable, "-B", ROOT / "trace/analyze-oneshot.py", path],
                          capture_output=True, encoding="utf-8", timeout=120)


class OneShotTests(unittest.TestCase):
    def test_serial_archives_match_all_recorded_boots(self):
        extract = runpy.run_path(str(ROOT / "scripts/read-serial.py"))["extract"]
        logs = sorted(CAPTURE.rglob("serial.log"))
        self.assertEqual(len(logs), 23)
        boot_ids = set()
        recovered = []
        files = 0
        for log in logs:
            trial = log.parent
            with self.subTest(trial=trial.relative_to(CAPTURE)), tempfile.TemporaryDirectory() as d:
                dest = Path(d)
                with redirect_stdout(io.StringIO()):
                    extract(log, dest)
                boot_ids.add((dest / "boot-id.txt").read_text().strip())
                for member in dest.iterdir():
                    original = trial / member.name
                    if member.name == "archive-recovery.txt":
                        # The host writes this diagnostic with its native line endings.
                        self.assertEqual(member.read_text(), original.read_text())
                        recovered.append(trial.relative_to(CAPTURE).as_posix())
                    else:
                        self.assertEqual(member.read_bytes(), original.read_bytes(), member.name)
                        files += 1
        self.assertEqual(len(boot_ids), 23)
        self.assertEqual(files, 307)
        self.assertEqual(recovered, ["native/03/baseline"])

    def test_stock_activity_trace(self):
        source = CAPTURE / "activity"
        tables = ("oneshot-activity.tsv", "oneshot-events.tsv", "oneshot-pm.tsv")
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "activity"
            shutil.copytree(source, dest, ignore=shutil.ignore_patterns(*tables))
            subprocess.run([sys.executable, "-B", ROOT / "trace/analyze-oneshot-activity.py", dest],
                           check=True, stdout=subprocess.PIPE, timeout=120)
            for name in tables:
                self.assertEqual(read(dest/name), read(source/name), name)

    def test_paired_tables_from_raw_data(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "observations"
            derived = ("cases.tsv", "boots.tsv", "matched.tsv", "oneshot-lapic.tsv", "tick-writes.tsv")
            shutil.copytree(CAPTURE, dest, ignore=shutil.ignore_patterns(*derived, "activity", "*.png"))
            p = analyze(dest)
            self.assertEqual(p.returncode, 0, p.stderr)
            for name in ("cases.tsv", "boots.tsv", "matched.tsv"):
                self.assertEqual(read(dest/name), read(CAPTURE/name), name)
            cases = read(dest/"cases.tsv")
            self.assertEqual(len(cases), 12 * len(read(dest/"boots.tsv")))
            for case in cases:
                self.assertEqual(case["verdict"] == "FAILED", int(case["late_ns"]) >= 40_000_000)
                self.assertEqual(bool(case["final_mono_ns"]), case["lapic"] == "candidate")
                if case["treatment"] != "default":
                    self.assertFalse(case["lapic"])

    def test_guest_mismatch_and_missing_marker_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "observations"
            shutil.copytree(CAPTURE / "03", dest / "03")
            guest = dest / "03/custom"
            identity = guest / "host-boot-id.txt"
            original = identity.read_bytes()
            identity.write_text("unrelated-boot\n")
            p = analyze(dest)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("different host boots", p.stderr)
            identity.write_bytes(original)
            (guest / "port.bin").write_bytes(b"PSED")
            p = analyze(dest)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("port bytes differ", p.stderr)
            self.assertFalse((dest / "cases.tsv").exists())

    def test_original_binary_and_serial_power_controls(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "native"
            source = CAPTURE / "native"
            names = ("native-boots.tsv", "native-cases.tsv", "oneshot-activity.tsv",
                     "oneshot-pm.tsv", "oneshot-events.tsv")
            shutil.copytree(source, dest, ignore=shutil.ignore_patterns(*names))
            p = subprocess.run([sys.executable, "-B", ROOT / "trace/analyze-oneshot-native.py", dest],
                               capture_output=True, encoding="utf-8", timeout=120)
            self.assertEqual(p.returncode, 0, p.stderr)
            for name in names[:2]:
                self.assertEqual(read(dest/name), read(source/name))
            traced = read(dest / "02/baseline/oneshot-pm.tsv")
            self.assertEqual(len(traced), 12)
            self.assertEqual({r["queue_comm"] for r in traced}, {"tee"})
            self.assertEqual(sum(int(r["other_cpu_pm_count"]) for r in traced), 1)
            self.assertTrue(all(int(r["prior_pm_count"]) == 0
                                for r in read(dest / "03/baseline/oneshot-pm.tsv")))


if __name__ == "__main__":
    unittest.main()
