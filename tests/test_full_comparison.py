"""Audit the two uninstrumented TimerLab v1 boots, including nested results."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PAIR = ROOT / "results/v1-comparison"
TESTS = ("posix_timers", "nanosleep", "nsleep-lat", "set-timer-lat", "mqueue-lat",
         "inconsistency-check", "raw_skew", "threadtest", "rtcpie")
BOUND = 40_000_000


def script(name, *args):
    return subprocess.check_output([sys.executable, "-B", "-X", "utf8", ROOT / "scripts" / name, *args],
                                   encoding="utf-8")


class FullComparison(unittest.TestCase):
    def test_matching_inputs_and_report(self):
        stock, custom = PAIR / "baseline", PAIR / "custom"
        # compare.py also checks distinct boot IDs and the QEMU, image and test hashes.
        self.assertEqual(script("compare.py", stock, custom).strip(),
                         (PAIR / "comparison.md").read_text(encoding="utf-8").strip())
        for path, release, hz in ((stock, "6.8.0-155-generic", 1000), (custom, "6.8.12-timerlab", 250)):
            with self.subTest(variant=path.name):
                self.assertEqual((path / "kernel-release.txt").read_text().strip(), release)
                self.assertIn(f"CONFIG_HZ={hz}", (path / "kernel.config").read_text().splitlines())
                self.assertEqual((path / "clocksource.txt").read_text().strip(), "kvm-clock")
                self.assertEqual((path / "runner-exit.txt").read_text().strip(), "0")
                self.assertEqual((path / "test-list.txt").read_text().splitlines(), list(TESTS))
                self.assertNotEqual((path / "boot-id.txt").read_bytes(),
                                    (ROOT / "results" / path.name / "boot-id.txt").read_bytes())

    def test_serial_transcripts_and_archives(self):
        for variant in ("baseline", "custom"):
            path = PAIR / variant
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as tmp:
                serial = path / "serial.log"
                lines = serial.read_bytes().splitlines()
                start = lines.index(b"TAP version 13")
                end = lines.index(b"Timer output saved in /run/timer-results")
                self.assertEqual(lines[start:end], (path / "timers.tap").read_bytes().splitlines())
                self.assertIn(b"timerlab: guest shutting down (status 0)", lines)
                script("read-serial.py", serial, tmp)
                members = list(Path(tmp).iterdir())
                self.assertEqual(len(members), 13)
                for entry in members:
                    self.assertEqual(entry.read_bytes(), (path / entry.name).read_bytes(), entry.name)

    def test_nine_programs(self):
        for variant in ("baseline", "custom"):
            tap = (PAIR / variant / "timers.tap").read_text()
            self.assertEqual(tap.splitlines()[:2], ["TAP version 13", "1..9"])
            top = re.findall(r"^(ok|not ok) (\d+) selftests: timers: (\S+)(.*)$", tap, re.M)
            self.assertEqual([(int(n), name) for _, n, name, _ in top], list(enumerate(TESTS, 1)))
            blocks = re.split(r"^# selftests: timers: (\S+)\n", tap, flags=re.M)
            self.assertEqual(blocks[1::2], list(TESTS))
            for (status, _, name, extra), section in zip(top, blocks[2::2]):
                with self.subTest(variant=variant, program=name):
                    self.assertEqual(extra, "" if status == "ok" else " # exit=1")
                    self.assertEqual(status == "ok", self.check_details(name, section))

    def check_details(self, name, section):
        plan = {"posix_timers": 6, "nanosleep": 12, "nsleep-lat": 9, "inconsistency-check": 12}
        if name in plan:
            self.assertIn(f"# 1..{plan[name]}", section.splitlines())
            # nsleep-lat prints a latency diagnostic immediately before "not ok".
            rows = re.findall(r"(?:^# |:)(not ok|ok) (\d+) (.*)$", section, re.M)
            self.assertEqual([int(n) for _, n, _ in rows], list(range(1, plan[name] + 1)))
            skipped = sum(detail.startswith("# SKIP") for _, _, detail in rows)
            failed = sum(status == "not ok" for status, _, _ in rows)
            passed = len(rows) - skipped - failed
            self.assertIn(f"# # Totals: pass:{passed} fail:{failed} xfail:0 xpass:0 skip:{skipped} error:0",
                          section.splitlines())
            if name == "nsleep-lat":
                late = re.findall(r"Large (?:abs|rel) latency: (\d+) ns :not ok", section)
                self.assertEqual(len(late), failed)
                self.assertTrue(all(int(value) > BOUND for value in late))
            return failed == 0
        if name == "set-timer-lat":
            # This binary's TAP totals stay zero. Check the 60 individual measurements.
            checks = re.findall(r"^# (CLOCK_\S+)\s+(ABSTIME|RELTIME) (ONE-SHOT|PERIODIC) "
                                r"(timer fired early|max latency|count):\s+(\d+)(?: ns)? : \[(OK|FAILED)\]$",
                                section, re.M)
            self.assertEqual(len({row[:4] for row in checks}), 60)
            self.assertEqual(len(checks), 60)
            for _, _, _, metric, value, result in checks:
                valid = {"timer fired early": int(value) == 0, "max latency": int(value) < BOUND,
                         "count": int(value) == 1}
                self.assertEqual(valid[metric], result == "OK")
            return all(row[-1] == "OK" for row in checks)
        if name == "rtcpie":
            rates = re.findall(r"^# (\d+)Hz:\s+(.*)$", section, re.M)
            self.assertEqual([int(hz) for hz, _ in rates], [2, 4, 8, 16, 32, 64])
            for _, counts in rates:
                self.assertEqual(list(map(int, counts.split())), list(range(1, 21)))
            return "*** Test complete ***" in section
        outcomes = re.findall(r"\[(OK|FAILED)\]", section)
        self.assertEqual(len(outcomes), 1)
        return outcomes[0] == "OK"


if __name__ == "__main__":
    unittest.main()
