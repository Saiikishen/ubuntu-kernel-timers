#!/usr/bin/env bash
# Run inside the disposable Ubuntu guest. Some timers tests change system time.
set -euo pipefail

if [[ $# -ne 3 || -z $3 ]]; then
    echo "Usage: $0 INSTALLED_KSELFTEST_DIR NEW_RESULT_DIR SELFTEST_SOURCE_ID" >&2
    exit 2
fi
if (( EUID != 0 )); then
    echo "Run as root in the guest so privileged timer cases can run." >&2
    exit 2
fi
suite=$(realpath "$1")
result=$2
if [[ ! -x $suite/run_kselftest.sh || ! -f $suite/kselftest-list.txt ]] ||
   ! grep -q '^timers:' "$suite/kselftest-list.txt"; then
    echo "Expected an installed timers collection under $suite" >&2
    exit 2
fi
mkdir -p -- "$(dirname "$result")"
mkdir -- "$result"  # Keep earlier and interrupted runs intact.
result=$(realpath "$result")

release=$(uname -r)
printf '%s\n' "$release" > "$result/kernel-release.txt"
printf '%s\n' "$3" > "$result/selftest-source.txt"
cat /proc/version > "$result/kernel-version.txt"
cat /proc/cmdline > "$result/kernel-cmdline.txt"
cat /proc/sys/kernel/random/boot_id > "$result/boot-id.txt"
cp /etc/os-release "$result/os-release.txt"
lscpu > "$result/cpu.txt"
cat /sys/devices/system/clocksource/clocksource0/current_clocksource > "$result/clocksource.txt"
if [[ -r /proc/config.gz ]]; then
    gzip -dc /proc/config.gz > "$result/kernel.config"
elif [[ -r /boot/config-$release ]]; then
    cp "/boot/config-$release" "$result/kernel.config"
fi

# Hash both the executable tests and their runner using relative paths.
(
    cd "$suite"
    find -L timers kselftest run_kselftest.sh kselftest-list.txt -type f -print0 |
        LC_ALL=C sort -z | xargs -0 sha256sum
) > "$result/test-files.sha256"
runner_args=(-c timers)
if grep -Eq '(^|[[:space:]])lab\.focus=1([[:space:]]|$)' /proc/cmdline; then
    runner_args=(-t timers:nsleep-lat -t timers:set-timer-lat)
    printf '%s\n' nsleep-lat set-timer-lat > "$result/test-list.txt"
    cat /proc/stat > "$result/guest-stat-before.txt"
else
    sed -n 's/^timers://p' "$suite/kselftest-list.txt" > "$result/test-list.txt"
fi

export LC_ALL=C
set +e
"$suite/run_kselftest.sh" "${runner_args[@]}" 2>&1 | tee "$result/timers.tap"
statuses=("${PIPESTATUS[@]}")
set -e
if [[ -f $result/guest-stat-before.txt ]]; then
    cat /proc/stat > "$result/guest-stat-after.txt"
fi
if (( statuses[1] != 0 )); then
    echo "Could not write the test log." >&2
    exit 1
fi
printf '%s\n' "${statuses[0]}" > "$result/runner-exit.txt"
echo "Timer output saved in $result"
