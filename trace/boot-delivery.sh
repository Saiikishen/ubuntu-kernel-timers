#!/bin/bash
# Only the host trace reader runs as WSL root. The VM and guest collector
# run as the same unprivileged account and KVM group as the original trials.
set -euo pipefail
user=${1:?WSL account}; clock=${2:?clocksource}; out=${3:?output}; port=${4:?port}
kind=${5:-delivery}
[[ $kind == delivery || $kind == delivery-program || $kind == nsleep || $kind == nsleep-lite ]]
[[ $EUID == 0 && -d "$out" && ! -e "$out/pidfile-location.txt" ]]
cat /proc/sys/kernel/random/boot_id > "$out/host-boot-id.txt"
cat /sys/devices/system/clocksource/clocksource0/current_clocksource > "$out/wsl-clocksource.txt"
cat /sys/devices/system/clocksource/clocksource0/available_clocksource > "$out/wsl-available-clocksources.txt"
runuser -u "$user" -G kvm -- bash trace/frozen-bash.sh trace/boot.sh "$clock" "$out" "$port" "$kind" "${6:-}" &
boot=$!
collector=
runuser -u "$user" -- python3 -B trace/host-clock-pairs.py "$boot" "$out/host-clock-pairs.tsv" &
pairs=$!
cleanup() {
    if [[ -n $collector ]]; then kill "$collector" 2>/dev/null || true; fi
    if [[ -n $boot ]]; then kill "$boot" 2>/dev/null || true; fi
    if [[ -n $pairs ]]; then kill "$pairs" 2>/dev/null || true; fi
}
trap cleanup EXIT
for ((i=0; i<400; i++)); do
    [[ -s "$out/pidfile-location.txt" ]] && break
    kill -0 "$boot" 2>/dev/null || { wait "$boot"; exit 1; }
    sleep 0.025
done
[[ -s "$out/pidfile-location.txt" ]]
read -r pidfile < "$out/pidfile-location.txt"
if [[ $kind != nsleep-lite ]]; then
    bash trace/frozen-bash.sh trace/host-kvm.sh "$pidfile" "$out" "$kind" > "$out/host-collector.log" 2>&1 &
    collector=$!
fi
wait "$boot"
boot=
if [[ -n $collector ]]; then wait "$collector"; fi
collector=
wait "$pairs"
pairs=
