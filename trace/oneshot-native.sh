#!/bin/bash
# Executed inside a diskless guest. Use the installed, unmodified selftest and runner.
set -euo pipefail
mode=original
for arg in $(cat /proc/cmdline); do
    case "$arg" in lab.native=*) mode=${arg#*=} ;; esac
done
if [[ $0 == */run-timers.sh && $(uname -r) == *-generic && $mode != original ]]; then
    exec /opt/lab/oneshot-activity.sh "$@"
fi
out=$2
mkdir "$out"
uname -r > "$out/kernel-release.txt"
cat /proc/cmdline > "$out/kernel-cmdline.txt"
cat /proc/sys/kernel/random/boot_id > "$out/boot-id.txt"
echo "$3" > "$out/selftest-source.txt"
clock=/sys/devices/system/clocksource/clocksource0/current_clocksource
cat "$clock" > "$out/clocksource.txt"
(cd "$1"; sha256sum timers/set-timer-lat kselftest/runner.sh run_kselftest.sh) > "$out/probe.sha256"
# Only the virtual serial devices of this disposable guest can be changed.
shopt -s nullglob
{
    for device in /sys/bus/serial-base/devices/*; do
        f=$device/power/control
        [[ -f $f ]] || continue
        before=$(<"$f")
        if [[ $mode == awake && $before == auto ]]; then echo on > "$f"; fi
        printf '%s\t%s\t%s\t' "$(readlink -f "$device")" "$before" "$(<"$f")"
        cat "$device/power/autosuspend_delay_ms" 2>/dev/null || echo unknown
    done
} > "$out/serial-power.tsv"
sleep 4
cat /proc/interrupts > "$out/interrupts-before.txt"
set +e
if [[ $mode == quiet ]]; then
    "$1/run_kselftest.sh" -t timers:set-timer-lat 2>&1 | tee "$out/timers.tap" > /dev/null
    status=("${PIPESTATUS[@]}")
else
    "$1/run_kselftest.sh" -t timers:set-timer-lat 2>&1 | tee "$out/timers.tap"
    status=("${PIPESTATUS[@]}")
fi
set -e
[[ ${status[1]} == 0 && $(grep -c 'ONE-SHOT max latency:' "$out/timers.tap") == 12 ]]
echo "${status[0]}" > "$out/runner-exit.txt"
cat /proc/interrupts > "$out/interrupts-after.txt"
cat "$clock" > "$out/clocksource-after.txt"
