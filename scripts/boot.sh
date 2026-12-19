#!/usr/bin/env bash
# Boot an isolated Ubuntu guest; keep its serial transcript even on failure.
set -euo pipefail

if [[ $# != 2 || ( $1 != baseline && $1 != custom ) ]]; then
    echo "Usage: bash scripts/boot.sh {baseline|custom} NEW_RESULT_DIR" >&2
    exit 2
fi
lab=${LAB_DIR:-$HOME/ubuntu-kernel-timers-lab}
qemu=${QEMU_BIN:-$HOME/qemu-dev/build/qemu-system-x86_64}
focus=${FOCUS:-0}
case $focus in
    0) default_initrd=$lab/guest.cpio.gz ;;
    1) default_initrd=$lab/guest-focus.cpio.gz ;;
    *) echo "FOCUS must be 0 or 1." >&2; exit 2 ;;
esac
initrd=${GUEST_IMAGE:-$default_initrd}
if [[ $1 == baseline ]]; then
    kernel=$lab/baseline/vmlinuz
else
    kernel=$lab/kbuild/arch/x86/boot/bzImage
fi
[[ -x $qemu && -s $kernel && -s $initrd ]] || {
    printf 'Missing input. Check:\n  %s\n  %s\n  %s\n' "$qemu" "$kernel" "$initrd" >&2
    exit 1
}
script_dir=$(cd "$(dirname "$0")" && pwd)
out=$2
mkdir -p -- "$(dirname "$out")"
mkdir -- "$out"  # Preserve previous runs.

case ${ACCEL:-tcg} in
    kvm) accel=(-accel kvm -cpu "${CPU_MODEL:-host}") ;;
    tcg) accel=(-accel tcg,thread=multi -cpu "${CPU_MODEL:-max}") ;;
    *) echo "ACCEL must be kvm or tcg." >&2; exit 2 ;;
esac
cmdline="console=ttyS0,115200 rdinit=/init panic=-1 loglevel=4"
if [[ $focus == 1 ]]; then cmdline+=" lab.focus=1"; fi
case ${GUEST_CLOCKSOURCE:-auto} in
    auto) ;;
    tsc|hpet) cmdline+=" clocksource=$GUEST_CLOCKSOURCE" ;;
    *) echo "GUEST_CLOCKSOURCE must be auto, tsc or hpet." >&2; exit 2 ;;
esac
settings=(-machine pc-i440fx-10.0 "${accel[@]}" -smp 2 -m 1024M
          -nic none -display none -monitor none -serial stdio -no-reboot
          -append "$cmdline")
{
    printf 'variant=%s\n' "$1"
    printf 'qemu_version=%s\n' "$("$qemu" --version | head -n1)"
    printf 'qemu_sha256=%s\n' "$(sha256sum < "$qemu" | cut -d' ' -f1)"
    printf 'initramfs_sha256=%s\n' "$(sha256sum < "$initrd" | cut -d' ' -f1)"
    printf 'kernel_sha256=%s\n' "$(sha256sum < "$kernel" | cut -d' ' -f1)"
    printf 'settings='; printf ' %q' "${settings[@]}"; printf '\n'
} > "$out/host-manifest.txt"
printf 'Booting %s. Serial output: %s/serial.log\n' "$1" "$out"
pid_args=()
sampler_pid=
stop_sampler() {
    if [[ -n $sampler_pid ]]; then
        local pid=$sampler_pid
        sampler_pid=
        kill -TERM "$pid" 2>/dev/null || true
        wait "$pid"
    fi
}
if [[ $focus == 1 ]]; then
    [[ -r $script_dir/wsl-schedstat.py ]] || { echo "Missing WSL sampler." >&2; exit 1; }
    pid_args=(-pidfile "$out/qemu.pid")
    python3 "$script_dir/wsl-schedstat.py" "$out/qemu.pid" "$out/serial.log" \
        "$out/wsl-schedstat.tsv" > "$out/sampler.log" 2>&1 &
    sampler_pid=$!
    trap stop_sampler EXIT
fi
if timeout -k 15s "${BOOT_TIMEOUT:-3600}s" "$qemu" "${settings[@]}" \
        "${pid_args[@]}" -kernel "$kernel" -initrd "$initrd" </dev/null > "$out/serial.log" 2>&1; then
    sampler_status=0
    stop_sampler || sampler_status=$?
    python3 "$script_dir/read-serial.py" "$out/serial.log" "$out"
    if [[ $focus == 1 ]] && ! diff -u <(printf '%s\n' nsleep-lat set-timer-lat) "$out/test-list.txt"; then
        echo "Wrong test selection. Rebuild the focused guest image." >&2
        exit 1
    fi
    if (( sampler_status != 0 )); then
        echo "Guest results are saved. The WSL sampler failed (see $out/sampler.log)." >&2
        exit "$sampler_status"
    fi
else
    status=$?
    printf 'QEMU exited with status %d; see %s/serial.log\n' "$status" "$out" >&2
    exit "$status"
fi
