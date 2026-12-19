#!/usr/bin/env bash
# Run only the two read-only latency programs in WSL itself, outside QEMU.
set -euo pipefail
if [[ $# != 1 || $EUID == 0 ]]; then
    echo "Usage: run as the normal WSL user: bash wsl-reference.sh NEW_RESULT_DIR" >&2
    exit 2
fi
suite=${LAB_DIR:-"$HOME/ubuntu-kernel-timers-lab"}/kselftest
test -x "$suite/run_kselftest.sh"
out=$1
mkdir -p -- "$(dirname "$out")"
mkdir -- "$out"
uname -r > "$out/kernel-release.txt"
cat /sys/devices/system/clocksource/clocksource0/current_clocksource > "$out/clocksource.txt"
cat /proc/sys/kernel/random/boot_id > "$out/boot-id.txt"
grep -E '^(CapEff|Cpus_allowed_list):' /proc/self/status > "$out/process-limits.txt"
(cd "$suite"; sha256sum timers/nsleep-lat timers/set-timer-lat) > "$out/test-files.sha256"
date -u --iso-8601=seconds > "$out/start.txt"
set +e
LC_ALL=C "$suite/run_kselftest.sh" -t timers:nsleep-lat -t timers:set-timer-lat 2>&1 | cat > "$out/timers.tap"
statuses=("${PIPESTATUS[@]}")
set -e
(( statuses[1] == 0 )) || { echo "Could not write the TAP capture." >&2; exit 1; }
printf '%d\n' "${statuses[0]}" > "$out/runner-exit.txt"
date -u --iso-8601=seconds > "$out/end.txt"
grep -E '^(not )?ok [12] selftests: timers:' "$out/timers.tap"
