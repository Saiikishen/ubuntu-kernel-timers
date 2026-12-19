"""Add userspace observation markers to the pinned Ubuntu nsleep-lat.c."""

import argparse
from pathlib import Path
import subprocess
import tempfile


def instrument(source):
    edits = [
        ('#include "../kselftest.h"', '#include "../kselftest.h"\n#include "nsleep-markers.h"'),
        ("\tksft_print_header();", "\tsleep_observe_init();\n\tksft_print_header();"),
        ("\tksft_finished();", "\tsleep_finish();\n\tksft_finished();"),
        ("\tif (clock_nanosleep(clockid, 0, &target, NULL))", """
    struct sleep_sample *sample = sleep_begin(clockid, "warmup", ns, 0);
    struct timespec sample_start, sample_end;
    clock_gettime(clockid, &sample_start);
    int rc = clock_nanosleep(clockid, 0, &target, NULL);
    clock_gettime(clockid, &sample_end);
    sleep_end(sample, sample_start, sample_end, target, rc);
    if (rc)"""),
        ("\tfor (i = 0; i < count; i++)\n\t\tclock_nanosleep(clockid, 0, &target, NULL);", """
    for (i = 0; i < count; i++) {
        sample = sleep_begin(clockid, "relative", ns, i + 1);
        clock_gettime(clockid, &sample_start);
        rc = clock_nanosleep(clockid, 0, &target, NULL);
        clock_gettime(clockid, &sample_end);
        sleep_end(sample, sample_start, sample_end, target, rc);
    }"""),
        ("\tif (((timespec_sub(start, end)/count)-ns) > UNRESONABLE_LATENCY)", """
    sleep_group_record(clockid, "relative", ns, count, sleep_ns(start), sleep_ns(end),
                       timespec_sub(start, end), timespec_sub(start, end)/count - ns);
    if (((timespec_sub(start, end)/count)-ns) > UNRESONABLE_LATENCY)"""),
        ("\t\tclock_gettime(clockid, &start);\n\t\ttarget = timespec_add(start, ns);",
         '        sample = sleep_begin(clockid, "absolute", ns, i + 1);\n'
         '\t\tclock_gettime(clockid, &start);\n\t\ttarget = timespec_add(start, ns);'),
        ("\t\tclock_nanosleep(clockid, TIMER_ABSTIME, &target, NULL);",
         "\t\trc = clock_nanosleep(clockid, TIMER_ABSTIME, &target, NULL);"),
        ("\t\tlatency += timespec_sub(target, end);",
         "\t\tsleep_end(sample, start, end, target, rc);\n\t\tlatency += timespec_sub(target, end);"),
        ("\tif (latency/count > UNRESONABLE_LATENCY)", """
    sleep_group_record(clockid, "absolute", ns, count, -1, -1, latency, latency/count);
    if (latency/count > UNRESONABLE_LATENCY)"""),
    ]
    for old, new in edits:
        if source.count(old) != 1:
            raise ValueError(f"unexpected nsleep-lat source near {old!r}")
        source = source.replace(old, new)
    return source


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        patched = Path(work) / "nsleep-lat.c"
        patched.write_text(instrument(args.source.read_text()), encoding="utf-8")
        subprocess.run(["gcc", "-O3", "-Wl,-no-as-needed", "-D_GNU_SOURCE", "-Wall",
                        "-I", str(args.source.resolve().parent),
                        "-I", str(Path(__file__).resolve().parent),
                        str(patched), "-o", str(args.output), "-lrt"], check=True)
