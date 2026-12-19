#!/bin/bash
# Optional stock guest only. The small custom kernel has no ftrace support.
set -euo pipefail
out=${2:?missing guest result directory}
root=/sys/kernel/tracing
if [[ ! -d $root/events ]]; then mount -t tracefs tracefs "$root"; fi
tr=$root/instances/timerlab-oneshot
mkdir "$tr"
trap 'echo 0 > "$tr/tracing_on"' EXIT
echo 0 > "$tr/tracing_on"
echo mono > "$tr/trace_clock"
echo 8192 > "$tr/buffer_size_kb"

# Native x86-64 timer_settime is syscall 223. Keep its timestamp and PID
# but strip argument addresses. SIGRTMAX is the probe's notification signal.
echo 'id == 223' > "$tr/events/raw_syscalls/sys_enter/filter"
echo 'sig == 64' > "$tr/events/signal/signal_generate/filter"
events=(raw_syscalls/sys_enter signal/signal_generate
        timer/hrtimer_start timer/hrtimer_expire_entry
        timer/timer_expire_entry timer/timer_expire_exit
        irq_vectors/local_timer_entry irq_vectors/local_timer_exit
        workqueue/workqueue_queue_work)
for event in "${events[@]}"; do
    echo 1 > "$tr/events/$event/enable"
done
: > "$tr/trace"
echo 1 > "$tr/tracing_on"
/opt/lab/oneshot-guest.sh "$@"
echo 0 > "$tr/tracing_on"
cat "$tr/trace_clock" > "$out/trace-clock.txt"
printf '%s\n' "${events[@]}" > "$out/guest-events.txt"
for stats in "$tr"/per_cpu/cpu*/stats; do
    echo "${stats#"$tr"/}"
    cat "$stats"
done > "$out/trace-stats.txt"
sed -E 's/(sys_enter:).*/\1 timer_settime/' "$tr/trace" | gzip -1 > "$out/trace.txt.gz"
