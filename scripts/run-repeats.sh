#!/usr/bin/env bash
# Three blocked repetitions with one active VM at a time.
set -euo pipefail
[[ $# == 1 ]] || { echo "Usage: bash run-repeats.sh RESULTS_DIR" >&2; exit 2; }
script_dir=$(cd "$(dirname "$0")" && pwd)
out=$1
mkdir -p "$out"
exec 9<"$out"
flock -n 9 || { echo "Another experiment is using $out" >&2; exit 1; }
export FOCUS=1 CPU_MODEL=Nehalem-v1
if [[ ! -r /dev/kvm || ! -w /dev/kvm ]]; then
    echo "This comparison needs access to /dev/kvm as well as QEMU TCG." >&2
    exit 1
fi
if [[ ! -e "$out/sequence.tsv" ]]; then
    printf 'block\taccelerator\tkernel\tstart_utc\tend_utc\n' > "$out/sequence.tsv"
fi
while read -r block accel variant; do
    trial="$out/$accel/rep$block/$variant"
    if [[ -e "$trial" ]]; then
        if awk -F '\t' -v b="$block" -v a="$accel" -v v="$variant" \
            '$1 == b && $2 == a && $3 == v {seen=1} END {exit !seen}' "$out/sequence.tsv" &&
            [[ -s "$trial/timers.tap" && -s "$trial/runner-exit.txt" ]]; then
            continue
        fi
        echo "Incomplete trial at $trial; retain it separately before resuming." >&2
        exit 1
    fi
    started=$(date -u --iso-8601=seconds)
    ACCEL="$accel" bash "$script_dir/boot.sh" "$variant" "$trial"
    printf '%s\t%s\t%s\t%s\t%s\n' "$block" "$accel" "$variant" "$started" \
        "$(date -u --iso-8601=seconds)" >> "$out/sequence.tsv"
done <<'TRIALS'
1 kvm baseline
1 kvm custom
1 tcg custom
1 tcg baseline
2 tcg baseline
2 tcg custom
2 kvm custom
2 kvm baseline
3 kvm baseline
3 kvm custom
3 tcg custom
3 tcg baseline
TRIALS
