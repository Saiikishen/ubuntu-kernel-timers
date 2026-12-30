"""Bracket each one-shot clock read with drained COM2 markers."""

import argparse
from pathlib import Path
import subprocess
import tempfile


def instrument(source):
    changes = [
        ('#include "../kselftest.h"', '''#include "../kselftest.h"
#include <fcntl.h>
#include <sys/ioctl.h>
#include <termios.h>
static volatile sig_atomic_t lab_oneshot;
static int lab_port;

static void lab_marker(char value)
{
	int saved_errno = errno;
	if (write(lab_port, &value, 1) != 1)
		_exit(2);
	/* A successful tty write may still be buffered. Require both the
	 * driver queue and emulated 16550 transmitter to be empty before
	 * execution crosses a clock read. Avoid tcdrain's jiffy-sized sleep
	 * in the signal handler. Fail closed if this UART cannot confirm. */
	for (unsigned i = 0; ; ++i) {
		int queued, lsr;
		if (i >= 10000 || ioctl(lab_port, TIOCOUTQ, &queued) < 0 ||
		    ioctl(lab_port, TIOCSERGETLSR, &lsr) < 0)
			_exit(2);
		if (!queued && (lsr & TIOCSER_TEMT))
			break;
	}
	errno = saved_errno;
}'''),
        ("int signum = SIGRTMAX;", """int signum = SIGRTMAX;
	const int lab_only = getenv("TIMERLAB_SHOTS_ONLY") != NULL;

	struct termios tty;
	lab_port = open("/dev/ttyS1", O_WRONLY | O_NOCTTY | O_NONBLOCK);
	if (lab_port < 0 || tcgetattr(lab_port, &tty) != 0) {
		perror("ttyS1");
		return 2;
	}
	cfmakeraw(&tty);
	tty.c_cflag |= CLOCAL;
	if (cfsetispeed(&tty, B115200) || cfsetospeed(&tty, B115200) ||
	    tcsetattr(lab_port, TCSANOW, &tty)) {
		perror("ttyS1 settings");
		return 2;
	}
	lab_marker('P');"""),
        ("clock_gettime(clock_id, &start_time);", """lab_oneshot = !interval;
	if (lab_oneshot)
		lab_marker('S');
	clock_gettime(clock_id, &start_time);
	if (lab_oneshot)
		lab_marker('s');"""),
        ("clock_gettime(clock_id, &ts);", """if (lab_oneshot)
		lab_marker('e');
	clock_gettime(clock_id, &ts);
	if (lab_oneshot)
		lab_marker('E');"""),
        ("ret |= do_timer(clock_id, TIMER_ABSTIME);\n\t\tret |= do_timer(clock_id, 0);",
         """if (!lab_only) {
			ret |= do_timer(clock_id, TIMER_ABSTIME);
			ret |= do_timer(clock_id, 0);
		}"""),
        ("if (ret)\n\t\treturn ksft_exit_fail();",
         """lab_marker('D');
	if (ret)
		return ksft_exit_fail();"""),
    ]
    for original, replacement in changes:
        if source.count(original) != 1:
            raise ValueError(f"unexpected source: expected one instance of {original!r}")
        source = source.replace(original, replacement)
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
                        "-I", str(args.source.resolve().parent), str(patched), "-o",
                        str(args.output), "-lrt", "-lpthread", "-lm"], check=True)
