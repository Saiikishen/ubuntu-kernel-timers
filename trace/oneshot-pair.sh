#!/bin/bash
# Run the two variants concurrently under the same host clock discipline.
set -euo pipefail
account=$1
out=$2
mode=$3
first=$4
[[ $EUID == 0 && $account != root && ! -e $out ]]
case $mode in default|periodic|plain|original|observe|awake|quiet) ;; *) exit 2;; esac
case $first in baseline) second=custom;; custom) second=baseline;; *) exit 2;; esac
runuser -u "$account" -- mkdir -p "$out"
printf 'mode=%s\nfirst=%s\n' "$mode" "$first" > "$out/pair.txt"
python3 -B trace/tick-writer.py "$out/discipline" --seconds 350 &
observer=$!
stop() {
    if [[ -d "$out/discipline" ]]; then touch "$out/discipline/stop"; fi
    if [[ -n $observer ]]; then wait "$observer" || true; fi
}
trap stop EXIT
for ((i=0; i<200; i++)); do
    [[ -s $out/discipline/samples.tsv ]] && break
    kill -0 "$observer" || exit 1
    sleep .05
done
[[ -s $out/discipline/samples.tsv ]]
trial() {
    local dir=$out/$1
    runuser -u "$account" -- mkdir "$dir"
    cat /proc/sys/kernel/random/boot_id > "$dir/host-boot-id.txt"
    runuser -u "$account" -G kvm -- bash trace/frozen-bash.sh trace/oneshot-vm.sh "$1" "$dir" "$mode" &
    local vm=$!
    runuser -u "$account" -- python3 -B trace/host-clock-pairs.py "$vm" "$dir/host-clock-pairs.tsv" --interval 0.01 &
    local samples=$! collector= status=0
    if [[ $mode == default ]]; then
        for ((i=0; i<400; i++)); do
            [[ -s $dir/pidfile-location.txt ]] && break
            kill -0 "$vm" 2>/dev/null || break
            sleep .05
        done
        if [[ -s $dir/pidfile-location.txt ]]; then
            bash trace/frozen-bash.sh trace/host-kvm.sh "$(<"$dir/pidfile-location.txt")" "$dir" nsleep ttyS1 > "$dir/host-collector.log" 2>&1 &
            collector=$!
        fi
    fi
    wait "$vm" || status=$?
    wait "$samples" || status=$?
    if [[ -n $collector ]]; then
        wait "$collector" || echo "Optional LAPIC trace unavailable in $dir. Inspect host-collector.log." >&2
    fi
    return "$status"
}
echo "Starting $mode pair in $out, $first first"
trial "$first" &
a=$!
trial "$second" &
b=$!
status=0
wait "$a" || status=$?
wait "$b" || status=$?
kill -0 "$observer"
touch "$out/discipline/stop"
wait "$observer"
observer=
python3 -B trace/analyze-tick-writer.py "$out/discipline"
exit "$status"
