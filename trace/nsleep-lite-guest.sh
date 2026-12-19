#!/bin/bash
# Paired idle-tick control: identical userspace instrumentation on both boots.
set -eu
mkdir "${2:?new result directory}"
cd "$2"
bin=/opt/lab/nsleep-traced
uname -r > kernel-release.txt
sha256sum "$bin" > probe.sha256
cat /proc/cmdline > kernel-cmdline.txt
cat /proc/sys/kernel/random/boot_id > boot-id.txt
clock=/sys/devices/system/clocksource/clocksource0/current_clocksource
sleep 3
cat "$clock" > clocksource.txt
cat /proc/interrupts > interrupts-before.txt
rc=0
"$bin" > nsleep-output.tap 2>&1 || rc=$?
cat /proc/interrupts > interrupts-after.txt
cat "$clock" > clocksource-after.txt
echo "$rc" > nsleep-status.txt
cp nsleep-output.tap timers.tap
[[ $rc == 0 || $rc == 1 || $rc == 4 ]]
[[ -s nsleep-samples.tsv && -s nsleep-groups.tsv ]]
grep -q '^# Totals:' nsleep-output.tap
echo 0 > runner-exit.txt
