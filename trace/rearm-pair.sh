#!/bin/bash
# Run from the repo root. The caller chooses a fresh numbered output directory.
# LAB_DIR, CUSTOM_KERNEL and QEMU_BIN use the normal scripts/lab-paths.sh defaults.
set -euo pipefail
if [[ $# != 3 && $# != 5 ]]; then
    echo "Usage: bash trace/rearm-pair.sh ACCOUNT OUT baseline|custom [FIRST_CPUS SECOND_CPUS]" >&2
    exit 2
fi
account=$1 out=$2 first=$3
mask1=${4:-2,4} mask2=${5:-8,10}
case $first in baseline) second=custom;; custom) second=baseline;; *) exit 2;; esac
if [[ $EUID != 0 || ! -d /sys/kernel/tracing/instances || $(id -u -- "$account") == 0 ]]; then
    echo "Run the collector as root with tracefs available and a non-root guest account." >&2
    exit 2
fi
if [[ -z $out || -e $out || -L $out ]]; then
    echo "Choose a new output directory for this pair." >&2
    exit 2
fi
user=(runuser -u "$account" --)
guest=(runuser -u "$account" -G kvm --)
"${guest[@]}" python3 -B -c 'import os, sys
from lab.linux_host import cpu_sets
cpu_sets(sys.argv[1], 2, os.sched_getaffinity(0))' "$mask1:$mask2"
"${user[@]}" mkdir -p -- "$out"
printf 'mode=default\nfirst=%s\n' "$first" > "$out/pair.txt"
export TIMERLAB_LINUX_CAPTURE=1 TIMERLAB_SHOTS_ONLY=1

trial() {
    local variant=$1 dir=$out/$1 mask=$2 vm samples collector= status=0
    "${user[@]}" mkdir -- "$dir"
    cat /proc/sys/kernel/random/boot_id > "$dir/host-boot-id.txt"
    printf '%s\n' "$mask" > "$dir/cpu-set.txt"
    "${guest[@]}" taskset --cpu-list "$mask" bash trace/frozen-bash.sh trace/oneshot-vm.sh \
        "$variant" "$dir" default &
    vm=$!
    "${user[@]}" python3 -B trace/host-clock-pairs.py "$vm" "$dir/host-clock-pairs.tsv" --interval 0.01 &
    samples=$!
    for ((i=0; i<400; i++)); do
        [[ -s $dir/pidfile-location.txt ]] && break
        kill -0 "$vm" 2>/dev/null || break
        sleep 0.05
    done
    if [[ -s $dir/pidfile-location.txt ]]; then
        # The smaller nsleep trace set includes LAPIC writes and COM2 markers.
        bash trace/frozen-bash.sh trace/host-kvm.sh "$(<"$dir/pidfile-location.txt")" "$dir" \
            nsleep ttyS1 > "$dir/host-collector.log" 2>&1 &
        collector=$!
    fi
    wait "$vm" || status=$?
    wait "$samples" || status=$?
    if [[ -z $collector ]] || ! wait "$collector" || [[ ! -s $dir/host-trace.txt.gz ]]; then
        echo "Required LAPIC trace failed in $dir. Check pidfile-location.txt and host-collector.log." >&2
        return 1
    fi
    return "$status"
}

echo "Starting LAPIC pair in $out, $first on $mask1 and $second on $mask2"
trial "$first" "$mask1" &
a=$!
trial "$second" "$mask2" &
b=$!
status=0
wait "$a" || status=$?
wait "$b" || status=$?
exit "$status"
