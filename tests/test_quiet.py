"""Regression tests for empty, complete and damaged clock captures."""
import contextlib
import csv
import io
from pathlib import Path
import runpy
import tempfile
import unittest


TRACE = Path(__file__).resolve().parents[1] / "trace"
analyze_ticks = runpy.run_path(str(TRACE / "analyze-tick-writer.py"))["analyze"]
join_steps = runpy.run_path(str(TRACE / "join-clock-offset.py"))["join_steps"]
STATS = "cpu0\nentries: 2\noverrun: 0\ncommit overrun: 0\ndropped events: 0\n"
TICK_SAMPLES = (
    "raw_before_ns\tmono_ns\traw_after_ns\ttick_us\tfreq_scaled_ppm\tstate\n"
    "1100000000\t1100000001\t1100000002\t10000\t0\t0\n"
    "2800000000\t2800000001\t2800000002\t10000\t0\t0\n"
)
ENTRY = "systemd-timesyn-6 [000] ..... 1.500000: inject_offset: sec=1 nsec=9\n"
RETURN = "systemd-timesyn-6 [000] ..... 1.500001: inject_offset_ret: status=0\n"


def marked(marker, body=""):
    begin = f"python3-7 [000] ..... 1.000000: tracing_mark_write: {marker}_BEGIN\n"
    end = f"python3-7 [000] ..... 3.000000: tracing_mark_write: {marker}_END\n"
    return begin + body + end


class ClockCaptureTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.steps = self.root / "step-events"
        self.steps.mkdir()
        (self.steps / "stats.txt").write_text(STATS)
        (self.steps / "host.txt").write_text("boot_id=test\n")
        (self.steps / "events.txt").write_text(marked("CLOCK_OFFSET"))
        direct = self.root / "direct"
        direct.mkdir()
        (direct / "metadata.json").write_text('{"boot_id":"test"}')
        (direct / "events.tsv").write_text("before_raw_ns\tafter_raw_ns\tflags\n")
        (self.root / "stats.txt").write_text(STATS)
        (self.root / "samples.tsv").write_text(TICK_SAMPLES)
        (self.root / "adjustments.txt").write_text(marked("TICK_CAPTURE"))

    def test_quiet_interval_produces_header_only_reports(self):
        trial = self.root / "guest"
        trial.mkdir()
        (trial / "nsleep-clock-samples.tsv").write_text(
            "length_ns\tmode\thost_s_before_ns\thost_e_after_ns\n"
            "1000000000\trelative\t1200000000\t2200000000\n"
        )
        with contextlib.redirect_stdout(io.StringIO()) as output:
            analyze_ticks(self.root, trial)
            summary = join_steps(self.root)
        self.assertIn("No ADJ_TICK writes", output.getvalue())
        self.assertIn("No successful kernel offset injections", output.getvalue())
        self.assertEqual(summary, {"successful_injections": 0, "joined_to_ntp": 0, "joined_to_ptp_window": 0})
        for path in (self.root / "tick-writes.tsv", trial / "writer-during-sleep.tsv", self.root / "joined-steps.tsv"):
            with path.open() as stream:
                reader = csv.DictReader(stream, delimiter="\t")
                self.assertTrue(reader.fieldnames)
                self.assertEqual(list(reader), [])

    def test_tick_change_without_write_is_rejected(self):
        (self.root / "samples.tsv").write_text(TICK_SAMPLES.replace("\t10000\t", "\t9167\t", 1))
        with self.assertRaisesRegex(ValueError, "disagrees"):
            analyze_ticks(self.root)

    def test_unpaired_tick_request_is_rejected(self):
        request = "chronyd-5 [000] ..... 1.500000: request: modes=16386 tick_us=9167 freq_scaled_ppm=0\n"
        (self.root / "adjustments.txt").write_text(marked("TICK_CAPTURE", request))
        with self.assertRaisesRegex(ValueError, "unpaired"):
            analyze_ticks(self.root)

    def test_missing_and_mismatched_boundaries_are_rejected(self):
        recording = marked("CLOCK_OFFSET")
        for broken in (recording.splitlines()[0], recording + recording,
                       recording.replace("python3-7", "python3-8", 1),
                       recording.replace("3.000000", "0.999999")):
            with self.subTest(trace=broken), self.assertRaises(ValueError):
                (self.steps / "events.txt").write_text(broken)
                join_steps(self.root)

    def test_loss_or_truncation_cannot_be_reported_as_silence(self):
        for bad in ("", STATS.replace("overrun: 0", "overrun: 1"), STATS.split("dropped")[0]):
            with self.subTest(stats=bad), self.assertRaises(ValueError):
                (self.root / "stats.txt").write_text(bad)
                analyze_ticks(self.root)
        count = "# entries-in-buffer/entries-written: 4/4   #P:1\n"
        (self.steps / "events.txt").write_text(count + marked("CLOCK_OFFSET"))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            join_steps(self.root)
        (self.steps / "events.txt").write_text(marked("CLOCK_OFFSET"))
        (self.steps / "probe-profile.tsv").write_text("probe\thits\tmisses\ninject_offset\t0\t1\n")
        with self.assertRaisesRegex(ValueError, "missed"):
            join_steps(self.root)

    def test_orphan_or_malformed_injections_are_rejected(self):
        for body in (ENTRY, RETURN, ENTRY + ENTRY, ENTRY + RETURN.replace("status=0", "no-status"),
                     ENTRY.replace("sec=1", "sec=?") + RETURN):
            with self.subTest(trace=body), self.assertRaises(ValueError):
                (self.steps / "events.txt").write_text(marked("CLOCK_OFFSET", body))
                join_steps(self.root)

    def test_injections_do_not_require_ntp_and_failed_calls_are_distinct(self):
        events = self.steps / "events.txt"
        events.write_text(marked("CLOCK_OFFSET", ENTRY + RETURN))
        summary = join_steps(self.root)
        self.assertEqual(summary["successful_injections"], 1)
        self.assertEqual(summary["joined_to_ntp"], 0)
        events.write_text(marked("CLOCK_OFFSET", ENTRY + RETURN.replace("status=0", "status=-22")))
        with contextlib.redirect_stdout(io.StringIO()):
            summary = join_steps(self.root)
        self.assertEqual(summary["successful_injections"], 0)
        self.assertEqual(summary["failed_injections"], 1)

    def test_incomplete_or_mismatched_ntp_capture_is_rejected(self):
        ntp = self.root / "ntp"
        ntp.mkdir()
        with self.assertRaises(FileNotFoundError):
            join_steps(self.root)
        (ntp / "meta.json").write_text('{"boot_id":"other"}')
        with self.assertRaisesRegex(ValueError, "same boot"):
            join_steps(self.root)
        (ntp / "meta.json").write_text('{"boot_id":"test"}')
        header = "packet\tignored\toffset_us\tread_end_raw_ns\n"
        for data in ("", header, header + "1\t0\t10\n"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                (ntp / "packets.tsv").write_text(data)
                join_steps(self.root)


if __name__ == "__main__":
    unittest.main()
