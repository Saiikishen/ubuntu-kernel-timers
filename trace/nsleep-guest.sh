#!/bin/bash
# Inside a disposable guest: run the instrumented upstream nsleep-lat workload.
set -euo pipefail
out=${2:?missing result directory}
mkdir "$out"
cd "$out"
bin=/opt/lab/nsleep-traced
uname -r > kernel-release.txt
sha256sum "$bin" > probe.sha256
cat /proc/cmdline > kernel-cmdline.txt
cat /proc/sys/kernel/random/boot_id > boot-id.txt
cat /proc/timer_list > guest-timer-list.txt
cat /proc/interrupts > interrupts-before.txt
clockdir=/sys/devices/system/clocksource/clocksource0
cat "$clockdir/available_clocksource" > available-clocksources.txt
for dev in /sys/devices/system/clockevents/*/current_device; do
    printf '%s\t%s\n' "$dev" "$(cat "$dev")"
done > clockevents-before.tsv

root=/sys/kernel/tracing
if [[ ! -d $root/events ]]; then mount -t tracefs tracefs "$root"; fi
tr=$root/instances/timerlab-sleep
mkdir "$tr"
echo 0 > "$tr/tracing_on"
echo mono > "$tr/trace_clock"
cat "$tr/trace_clock" > trace-clock.txt
grep -Fq '[mono]' trace-clock.txt
echo 12288 > "$tr/buffer_size_kb"
echo 'p:timerlab/clockevent_request clockevents_program_event expires=%si:s64' >> "$root/kprobe_events"
echo 'p:timerlab/lapic_program lapic_next_event ticks=%di:u64' >> "$root/kprobe_events"
pid=
cleanup() {
    [[ -z $pid ]] || kill -KILL "$pid" 2>/dev/null || true
    echo 0 > "$tr/tracing_on"
}
trap cleanup EXIT
(kill -STOP "$BASHPID"; exec "$bin") > nsleep-output.tap 2>&1 &
pid=$!
echo "$pid" > probe-pid.txt
for ((i=0; i<500; i++)); do
    grep -Eq '^State:[[:space:]]+T' "/proc/$pid/status" && break
    sleep 0.01
done
grep -Eq '^State:[[:space:]]+T' "/proc/$pid/status"
echo "common_pid == $pid" > "$tr/events/timer/hrtimer_start/filter"
echo "pid == $pid" > "$tr/events/sched/sched_waking/filter"
echo "pid == $pid" > "$tr/events/sched/sched_wakeup/filter"
echo "next_pid == $pid" > "$tr/events/sched/sched_switch/filter"
events=(timer/hrtimer_start timer/hrtimer_expire_entry
        sched/sched_waking sched/sched_wakeup sched/sched_switch
        timerlab/clockevent_request timerlab/lapic_program
        irq_vectors/local_timer_entry irq_vectors/local_timer_exit)
printf '%s\n' "${events[@]}" > guest-events.txt
for event in "${events[@]}"; do
    cat "$tr/events/$event/format" >> event-formats.txt
    echo 1 > "$tr/events/$event/enable"
done
sleep 3
cat "$clockdir/current_clocksource" > clocksource.txt
: > "$tr/trace"
echo 1 > "$tr/tracing_on"
kill -CONT "$pid"
if wait "$pid"; then rc=0; else rc=$?; fi
pid=
echo 0 > "$tr/tracing_on"
echo "$rc" > nsleep-status.txt
cat "$clockdir/current_clocksource" > clocksource-after.txt
cat /proc/interrupts > interrupts-after.txt
for stats in "$tr"/per_cpu/cpu*/stats; do
    echo "${stats#"$tr"/}"
    cat "$stats"
done > trace-stats.txt
gzip -1c "$tr/trace" > trace.txt.gz
cp nsleep-output.tap timers.tap
# kselftest returns 1 if a test fails and 4 if all tests skip. These are
# original test outcomes. Independently check whether collection completed.
[[ $rc == 0 || $rc == 1 || $rc == 4 ]]
[[ -s nsleep-samples.tsv && -s nsleep-groups.tsv ]]
grep -q '^# Totals:' nsleep-output.tap
echo 0 > runner-exit.txt
printf 'Captured nsleep-lat, selftest exit %d; collection complete\n' "$rc"
