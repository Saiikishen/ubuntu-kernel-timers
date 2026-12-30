#!/usr/bin/env bash
# Private WSL-host trace for a single two-vCPU QEMU/KVM timer lab boot.
set -euo pipefail
pidfile=${1:?QEMU pidfile}
out=${2:?existing trial directory}
kind=${3:-delivery}
here=$(cd "$(dirname "$0")" && pwd)
root=/sys/kernel/tracing
[[ $EUID == 0 && -d $out && -d $root/instances && ! -e $out/host-trace.txt.gz ]]
for ((n=0; n<1200; n++)); do
    [[ -s $pidfile ]] && break
    sleep 0.05
done
read -r vm < "$pidfile"
[[ $vm =~ ^[1-9][0-9]*$ && -d /proc/$vm/task ]]
declare -a tids=()
for ((n=0; n<2400; n++)); do
    [[ -d /proc/$vm/task ]] || { echo 'QEMU exited before vCPU discovery' >&2; exit 1; }
    for file in /proc/"$vm"/task/*/comm; do
        read -r comm < "$file" || continue
        if [[ $comm =~ ^CPU\ ([01])/KVM$ ]]; then
            vcpu=${BASH_REMATCH[1]}
            task=${file%/comm}
            tids[vcpu]=${task##*/}
        fi
    done
    [[ -n ${tids[0]:-} && -n ${tids[1]:-} ]] && break
    sleep 0.05
done
[[ -n ${tids[0]:-} && -n ${tids[1]:-} ]]
local_tids=("${tids[@]}")
tr="$root/instances/timerlab-host-$$"
mkdir "$tr"
cleanup() {
    echo 0 > "$tr/tracing_on"
    rmdir "$tr"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
echo 0 > "$tr/tracing_on"
echo mono_raw > "$tr/trace_clock"
cat "$tr/trace_clock" > "$out/host-clock.txt"
grep -Fq '[mono_raw]' "$out/host-clock.txt"
echo 12288 > "$tr/buffer_size_kb"
echo 1 > "$tr/options/hash-ptr"
resolved=$(python3 "$here/host-tids.py" "$tr" "$vm" "${local_tids[@]}")
mapfile -t tids <<< "$resolved"
[[ ${#tids[@]} == 2 && ${tids[0]} =~ ^[1-9][0-9]*$ && ${tids[1]} =~ ^[1-9][0-9]*$ ]]
printf 'vcpu\ttid\n0\t%s\n1\t%s\n' "${tids[0]}" "${tids[1]}" > "$out/host-vcpus.tsv"
printf 'vcpu\tdistro_tid\thost_trace_tid\n0\t%s\t%s\n1\t%s\t%s\n' "${local_tids[0]}" "${tids[0]}" "${local_tids[1]}" "${tids[1]}" > "$out/host-pid-namespaces.tsv"
cpus="(common_pid == ${tids[0]} || common_pid == ${tids[1]})"
tasks="(pid == ${tids[0]} || pid == ${tids[1]})"
printf 'event\tscope\n' > "$out/host-events.tsv"
: > "$out/host-event-formats.txt"
enable() {
    local event=$1 condition=$2 scope=$3
    local base="$tr/events/$event"
    echo "$condition" > "$base/filter"
    echo 1 > "$base/enable"
    printf '%s\t%s\n' "$event" "$scope" >> "$out/host-events.tsv"
    cat "$base/format" >> "$out/host-event-formats.txt"
}
kvm_events=(kvm_inj_virq kvm_hv_timer_state)
if [[ $kind != nsleep ]]; then
    kvm_events+=(kvm_entry kvm_exit kvm_vcpu_wakeup kvm_halt_poll_ns kvm_wait_lapic_expire kvm_apic_accept_irq kvm_apicv_accept_irq)
fi
for name in "${kvm_events[@]}"; do
    enable "kvm/$name" "$cpus" 'lab vCPU execution contexts'
done
if [[ ${4:-} == ttyS1 ]]; then
    enable kvm/kvm_pio "$cpus && port == 760" 'lab vCPU marker port COM2'
else
    enable kvm/kvm_pio "$cpus && port == 233" 'lab vCPU marker port E9'
fi
# Legacy xAPIC and x2APIC forms of LVT Timer, Initial Count and Divide Configuration.
enable kvm/kvm_apic "$cpus && (reg == 800 || reg == 896 || reg == 992)" 'lab vCPU LAPIC timer registers'
enable kvm/kvm_msr "$cpus && write == 1 && (ecx == 1760 || ecx == 2098 || ecx == 2104 || ecx == 2110)" 'lab vCPU TSC deadline and x2APIC timer register writes'
if [[ $kind != nsleep ]]; then
    for name in sched_waking sched_wakeup sched_migrate_task; do
        enable "sched/$name" "$tasks" 'target is a lab vCPU thread'
    done
    enable sched/sched_switch "prev_pid == ${tids[0]} || prev_pid == ${tids[1]} || next_pid == ${tids[0]} || next_pid == ${tids[1]}" 'switch to or from a lab vCPU thread'
fi
# Module-local callback names can be stripped. Use the KVM code range and link
# expiration in arbitrary interrupt context to in-scope hashed timer tokens.
read -r low < /sys/module/kvm/sections/.text
read -r high < /sys/module/kvm/sections/.rodata
[[ $low =~ ^0x[[:xdigit:]]+$ && $high =~ ^0x[[:xdigit:]]+$ && $low < $high ]]
kvm_fn="(function >= $low && function < $high)"
enable timer/hrtimer_start "$cpus && $kvm_fn" 'KVM module timer armed by a lab vCPU thread'
enable timer/hrtimer_expire_entry "$kvm_fn" 'KVM module timers, retained only for tokens armed by a lab vCPU'
uname -r > "$out/host-kernel-release.txt"
printf 'phase\traw_before_ns\tmono_ns\traw_after_ns\n' > "$out/host-mono-raw.tsv"
sample_clocks() {
    python3 -c 'import sys,time
for _ in range(16):
    a=time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    b=time.monotonic_ns()
    c=time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    print(sys.argv[1],a,b,c,sep="\t")' "$1" >> "$out/host-mono-raw.tsv"
}
# Avoid recording early boot and the large serial archive after the workload.
port_file="$(dirname "$pidfile")/port.bin"
until grep -q '^timerlab: Linux ' "$out/serial.log" 2>/dev/null; do
    [[ -e /proc/$vm/task/${local_tids[0]}/comm ]] || { echo 'Guest exited before userspace' >&2; exit 1; }
    sleep 0.05
done
sample_clocks before
python3 "$here/host-time.py" "$out/host-discipline.tsv" before
: > "$tr/trace"
echo 1 > "$tr/tracing_on"
echo HOST_CAPTURE_BEGIN > "$tr/trace_marker"
expected=PPPPPPPPPPPPPPPPABWWWWWPPPPPPPPPPPPPPPPD
if [[ $kind == nsleep ]]; then expected='P(SE)+D'; fi
if [[ $kind == nsleep && ${4:-} == ttyS1 ]]; then expected='P(SseE){12}D'; fi
while [[ ! $(<"$port_file") =~ ^${expected}$ ]]; do
    [[ -e /proc/$vm/task/${local_tids[0]}/comm ]] || { echo 'Guest exited before complete port stream' >&2; exit 1; }
    sleep 0.025
done
echo HOST_CAPTURE_END > "$tr/trace_marker"
echo 0 > "$tr/tracing_on"
sample_clocks after
python3 "$here/host-time.py" "$out/host-discipline.tsv" after
for stats in "$tr"/per_cpu/cpu*/stats; do
    printf '%s\n' "${stats#"$tr"/}"
    cat "$stats"
done > "$out/host-trace-stats.txt"
proof=kvm_entry
if [[ $kind == nsleep ]]; then proof=kvm_hv_timer_state; fi
python3 "$here/host-scope.py" "$tr/trace" "$out/host-trace.txt.gz" "${tids[@]}" --vcpu-event "$proof"
if grep -Eq '^(overrun|commit overrun|dropped events):[[:space:]]*[1-9]' "$out/host-trace-stats.txt"; then
    echo 'WSL host ftrace buffer lost events' >&2; exit 1
fi
