#!/bin/bash
# Run as root inside the disposable x86 guest in place of the selftest runner.
set -euo pipefail
out=${2:?missing result directory}
mkdir "$out"
out=$(realpath "$out")
uname -r > "$out/kernel-release.txt"
clockdir=/sys/devices/system/clocksource/clocksource0
cat "$clockdir/available_clocksource" > "$out/available-clocksources.txt"
cat /proc/cmdline > "$out/kernel-cmdline.txt"
cat /proc/sys/kernel/random/boot_id > "$out/boot-id.txt"
probe=/opt/lab/periodic
capture=probe.tsv
args=("${TRACE_SAMPLES:-15}")
if [[ -x /opt/lab/upstream-timer ]]; then
    probe=/opt/lab/upstream-timer
    capture=upstream-output.txt
    args=()
fi
sha256sum "$probe" > "$out/probe.sha256"
root=/sys/kernel/tracing
if [[ ! -d "$root/events" ]]; then mount -t tracefs tracefs "$root"; fi
tr="$root/instances/timerlab"
mkdir "$tr"
echo 0 > "$tr/tracing_on"
echo mono > "$tr/trace_clock"
cat "$tr/trace_clock" > "$out/trace-clock.txt"
grep -Fq '[mono]' "$out/trace-clock.txt"
echo 4096 > "$tr/buffer_size_kb"
pid=
cleanup() {
    if [[ -n $pid ]]; then kill -KILL "$pid" 2>/dev/null || true; fi
    echo 0 > "$tr/tracing_on"
}
trap cleanup EXIT

# Stop before exec so the shell can install PID filters before any probe work.
(cd "$out"; kill -STOP "$BASHPID"; exec env TRACE_MARKER="$tr/trace_marker" \
    "$probe" "${args[@]}") > "$out/$capture" &
pid=$!
echo "$pid" > "$out/probe-pid.txt"
for ((attempt=0; attempt<500; attempt++)); do
    grep -Eq '^State:[[:space:]]+T' "/proc/$pid/status" && break
    sleep 0.01
done
grep -Eq '^State:[[:space:]]+T' "/proc/$pid/status"
events=(timer/hrtimer_start timer/hrtimer_expire_entry sched/sched_waking
        sched/sched_wakeup sched/sched_switch)
clockevents() {
    for device in /sys/devices/system/clockevents/*/current_device; do
        printf '%s\t%s\n' "$device" "$(cat "$device")"
    done
}
if [[ -f /opt/lab/trace-delivery ]]; then
    clockevents > "$out/clockevents-before.tsv"
    cat /proc/interrupts > "$out/interrupts-before.txt"
    if [[ -r /proc/timer_list ]]; then cat /proc/timer_list > "$out/guest-timer-list.txt"; fi
    dmesg | grep -Ei 'calibrat|apic|clockevent|pit|hpet' > "$out/guest-timer-boot.txt" || true
    for event in irq_vectors/local_timer_entry irq_vectors/local_timer_exit \
                 irq/irq_handler_entry irq/irq_handler_exit; do
        if [[ -e "$tr/events/$event/enable" ]]; then
            if [[ $event == irq/* ]]; then
                echo 'irq == 0 || irq == 8' > "$tr/events/$event/filter"
            fi
            events+=("$event")
        fi
    done
    if [[ -f /opt/lab/trace-program ]]; then
        # The guest is x86-64. Save the guest deadline and the count the
        # LAPIC driver writes. Both probes exist only inside this disposable VM.
        echo 'p:timerlab/clockevent_request clockevents_program_event expires=%si:s64' >> "$root/kprobe_events"
        echo 'p:timerlab/lapic_program lapic_next_event ticks=%di:u64' >> "$root/kprobe_events"
        events+=(timerlab/clockevent_request timerlab/lapic_program)
    fi
    printf '%s\n' "${events[@]}" > "$out/guest-events.txt"
fi
echo "common_pid == $pid" > "$tr/events/timer/hrtimer_start/filter"
echo "pid == $pid" > "$tr/events/sched/sched_waking/filter"
echo "pid == $pid" > "$tr/events/sched/sched_wakeup/filter"
echo "next_pid == $pid" > "$tr/events/sched/sched_switch/filter"
for event in "${events[@]}"; do
    cat "$tr/events/$event/format" >> "$out/event-formats.txt"
    echo 1 > "$tr/events/$event/enable"
done
: > "$tr/trace"
cat "$clockdir/current_clocksource" > "$out/clocksource.txt"
echo 1 > "$tr/tracing_on"
kill -CONT "$pid"
if wait "$pid"; then rc=0; else rc=$?; fi
pid=
echo 0 > "$tr/tracing_on"
cat "$clockdir/current_clocksource" > "$out/clocksource-after.txt"
if [[ -f /opt/lab/trace-delivery ]]; then
    clockevents > "$out/clockevents-after.tsv"
    cat /proc/interrupts > "$out/interrupts-after.txt"
fi
dmesg | grep -Ei 'clocksource|tsc:|unstable' > "$out/timekeeping-dmesg.txt" || true
for stats in "$tr"/per_cpu/cpu*/stats; do
    echo "$stats"
    cat "$stats"
done > "$out/trace-stats.txt"
gzip -1c "$tr/trace" > "$out/trace.txt.gz"
# Existing serial extractor recognizes these files; this is an instrumented probe.
echo "$rc" > "$out/runner-exit.txt"
if ((rc == 0)); then verdict=ok; else verdict='not ok'; fi
printf 'TAP version 13\n1..1\n%s 1 - instrumented periodic timer probe\n' "$verdict" > "$out/timers.tap"
printf 'Captured probe pid %s, exit %d, clocksource %s\n' "$(cat "$out/probe-pid.txt")" \
    "$rc" "$(cat "$out/clocksource.txt")"
