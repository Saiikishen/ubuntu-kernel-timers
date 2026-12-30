#!/bin/bash
# Non-root guest launcher for the paired one-shot experiment.
set -euo pipefail
variant=$1 out=$2 mode=$3
source scripts/lab-paths.sh
case $variant in
    baseline) kernel=$lab/baseline/vmlinuz ;;
    custom) kernel=$(custom_kernel_path) ;;
    *) exit 2 ;;
esac
image=$lab/trace/guest-oneshot.cpio.gz
shim=$lab/trace/qemu-stamp.so
cmdline="console=ttyS0,115200 rdinit=/init panic=-1 loglevel=4"
limit=265s
machine=pc-i440fx-10.0
timeout_opts=()
if [[ ${TIMERLAB_LINUX_CAPTURE:-0} == 1 ]]; then
    # Keep QEMU in the Python launcher's process group for coordinated cleanup.
    timeout_opts=(--foreground)
    limit=420s
    machine=${TIMERLAB_MACHINE:-pc-i440fx-10.0}
fi
case $mode in
    default|plain) ;;
    periodic) cmdline+=" nohz=off" ;;
    stress)
        case ${4:-} in idle|cpu|memory|io) ;; *) exit 2 ;; esac
        case ${5:-} in periodic) cmdline+=" nohz=off" ;; default) ;; *) exit 2 ;; esac
        image=$lab/trace/guest-stress.cpio.gz
        cmdline+=" lab.shots=only lab.stress=$4"
        limit=100s
        ;;
    original|observe|awake|quiet)
        image=$lab/trace/guest-oneshot-native.cpio.gz
        [[ $mode == original ]] || cmdline+=" lab.native=$mode"
        limit=310s
        ;;
    activity)
        [[ $variant == baseline ]]
        image=$lab/trace/guest-oneshot-activity.cpio.gz
        limit=420s
        ;;
    *) exit 2 ;;
esac
if [[ ${TIMERLAB_LINUX_CAPTURE:-0} == 1 && ${TIMERLAB_SHOTS_ONLY:-0} == 1 && $mode != stress ]]; then
    cmdline+=" lab.shots=only"
fi
scratch=$(mktemp -d /tmp/timerlab-shot.XXXXXXXX)
cleanup() {
    rm -f -- "$scratch"/{stamp.so,port.bin,raw.tsv,qemu.pid}
    rmdir "$scratch"
}
trap cleanup EXIT
cp "$shim" "$scratch/stamp.so"
touch "$scratch/port.bin"
settings=(-machine "$machine" -accel kvm -cpu host -smp 2 -m 1024M
          -nic none -display none -monitor none -serial stdio -no-reboot -append "$cmdline")
{
    echo "variant=$variant"
    echo "qemu_version=$("$qemu" -version | head -1)"
    for name in kernel image qemu shim; do
        printf '%s_sha256=%s\n' "$name" "$(sha256sum < "${!name}" | cut -d' ' -f1)"
    done
    printf 'settings='; printf ' %q' "${settings[@]}"; printf '\n'
} > "$out/host-manifest.txt"
if [[ $image == */guest-oneshot-native.cpio.gz ]]; then
    timeout -k 5s "$limit" "$qemu" "${settings[@]}" -kernel "$kernel" -initrd "$image" \
        </dev/null > "$out/serial.log" 2>&1
    python3 -B scripts/read-serial.py "$out/serial.log" "$out"
    [[ $(<"$out/clocksource.txt") == kvm-clock && $(<"$out/clocksource-after.txt") == kvm-clock ]]
    exit 0
fi
printf '%s\n' "$scratch/qemu.pid" > "$out/pidfile-location.txt"
timeout "${timeout_opts[@]}" -k 5s "$limit" env LD_PRELOAD="$scratch/stamp.so" \
    TIMERLAB_PORT_FILE="$scratch/port.bin" TIMERLAB_STAMPS="$scratch/raw.tsv" \
    "$qemu" "${settings[@]}" -kernel "$kernel" -initrd "$image" -pidfile "$scratch/qemu.pid" \
    -chardev "null,id=marks,logfile=$scratch/port.bin" \
    -serial chardev:marks </dev/null > "$out/serial.log" 2>&1
cp "$scratch/raw.tsv" "$out/qemu-raw.tsv"
cp "$scratch/port.bin" "$out/port.bin"
python3 -B scripts/read-serial.py "$out/serial.log" "$out"
[[ $(<"$out/runner-exit.txt") == 0 && $(<"$out/clocksource.txt") == kvm-clock &&
   $(<"$out/clocksource-after.txt") == kvm-clock && $(<"$out/port.bin") =~ ^P(SseE){12}D$ ]]
