#!/bin/bash
# Run the same one-shot measurement code on both kernels.
set -eu
mkdir "${2:?new result directory}"
cd "$2"
bin=/opt/lab/oneshot-traced
uname -r > kernel-release.txt
sha256sum "$bin" > probe.sha256
if [[ -x /opt/lab/stress-worker ]]; then
    bin=/opt/lab/stress-guest.sh
fi
cat /proc/cmdline > kernel-cmdline.txt
cat /proc/sys/kernel/random/boot_id > boot-id.txt
printf '%s\n' "$3" > selftest-source.txt
clock=/sys/devices/system/clocksource/clocksource0/current_clocksource
unset TIMERLAB_SHOTS_ONLY
if grep -qw 'lab[.]shots=only' kernel-cmdline.txt; then
    export TIMERLAB_SHOTS_ONLY=1
fi
sleep 4
cat "$clock" > clocksource.txt
if [[ -r /proc/timer_list ]]; then
    cat /proc/timer_list > guest-timer-list.txt
fi
cat /proc/interrupts > interrupts-before.txt
rc=0
"$bin" > timers.tap 2>&1 || rc=$?
echo "$rc" > test-exit.txt
cat /proc/interrupts > interrupts-after.txt
cat "$clock" > clocksource-after.txt
[[ $rc == 0 || $rc == 1 ]]
grep -q '^# Totals:' timers.tap
[[ $(grep -c 'ONE-SHOT max latency:' timers.tap) == 12 ]]
echo 0 > runner-exit.txt
