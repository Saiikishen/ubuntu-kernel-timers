"""Add observation hooks to the matching Ubuntu set-timer-lat.c at build time."""

import argparse
from pathlib import Path
import subprocess
import tempfile


def instrument(source):
    changes = [
        ('#include "../kselftest.h"', '#include "../kselftest.h"\n#include "upstream-markers.h"'),
        ('clock_gettime(clock_id, &ts);\n\talarmcount++;',
         '''if (lab_active)
		timerlab_handler_entry((unsigned)alarmcount + 1);
	clock_gettime(clock_id, &ts);
	if (lab_active)
		lab_signal(alarmcount, ts);
	alarmcount++;'''),
        ('clock_gettime(clock_id, &start_time);',
         '''if (clock_id == CLOCK_MONOTONIC && !flags && interval)
		lab_begin(*tm1);
	clock_gettime(clock_id, &start_time);'''),
        ('err = timer_settime(*tm1, flags, &its1, &its2);',
         '''if (lab_active) {
		lab_arm.before = lab_ns();
		timerlab_arm_before();
	}
	err = timer_settime(*tm1, flags, &its1, &its2);
	if (lab_active) {
		timerlab_arm_after();
		lab_arm.after = lab_ns();
		outb('B', 0xe9);
		lab_mark("TIMERLAB_ARM_END\\n", sizeof("TIMERLAB_ARM_END\\n") - 1);
	}'''),
        ('ret |= do_timer(clock_id, 0);', '''ret |= do_timer(clock_id, 0);
		if (clock_id == CLOCK_MONOTONIC) {
			lab_finish(alarmcount, start_time, max_latency_ns, timer_fired_early);
			return 0; /* Captured the target scenario; original verdict is in stdout. */
		}'''),
    ]
    for old, new in changes:
        if source.count(old) != 1:
            raise ValueError(f"unexpected source: expected one instance of {old!r}")
        source = source.replace(old, new)
    return source


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        patched = Path(work) / "set-timer-lat.c"
        patched.write_text(instrument(args.source.read_text()), encoding="utf-8")
        subprocess.run(["gcc", "-O3", "-Wl,-no-as-needed", "-D_GNU_SOURCE", "-Wall",
                        "-I", str(args.source.resolve().parent),
                        "-I", str(Path(__file__).resolve().parent), str(patched), "-o",
                        str(args.output), "-lrt", "-lpthread", "-lm"], check=True)
