#!/bin/bash
set -euo pipefail
clock=${1:?clocksource}; out=${2:?new capture directory}; port=${3:?loopback TCP port}
kind=${4:-markers}
case "$clock" in kvm-clock|hpet) ;; *) exit 2;; esac
[[ -d "$out" && ! -e "$out/serial.log" ]]
[[ "$port" =~ ^[0-9]+$ || ( $port == local && $kind == nsleep-lite ) ]]
here=$(cd "$(dirname "$0")" && pwd)
source "$here/../scripts/lab-paths.sh"
variant=${6:-baseline}
case $variant in
    baseline) kernel=$lab/baseline/vmlinuz ;;
    custom)
        [[ $port == local && $kind == nsleep-lite ]] || exit 2
        kernel=$(custom_kernel_path)
        ;;
    *) exit 2 ;;
esac
machine=pc-i440fx-10.0
timeout_opts=()
if [[ $port == local ]]; then
    timeout_opts=(--foreground)
    machine=${TIMERLAB_MACHINE:-pc-i440fx-10.0}
fi
# The loader splits LD_PRELOAD on spaces or colons. A private guest run
# directory keeps its paths usable even when the lab path contains spaces.
scratch=$(mktemp -d /tmp/timerlab-io.XXXXXXXX)
observer=
cleanup() {
    if [[ -n $observer ]]; then kill "$observer" 2>/dev/null || true; fi
    rm -f -- "$scratch"/{qemu-stamp.so,qemu.pid,port.bin,raw.tsv,witness.bin}
    rmdir "$scratch"
}
trap cleanup EXIT
cp "$lab/trace/qemu-stamp.so" "$scratch/qemu-stamp.so"
touch "$scratch/port.bin"
extra=()
limit=180s
case $kind in
    markers) image=$lab/trace/guest.cpio.gz ;;
    nsleep|nsleep-lite)
        image=$lab/trace/guest-$kind.cpio.gz
        extra+=(-pidfile "$scratch/qemu.pid")
        printf '%s\n' "$scratch/qemu.pid" > "$out/pidfile-location.txt"
        limit=360s
        ;;
    witness|upstream|delivery|delivery-program)
        image=$lab/trace/guest-$kind.cpio.gz
        truncate -s 1M "$scratch/witness.bin"
        extra=(-object "memory-backend-file,id=page,size=1M,share=on,mem-path=$scratch/witness.bin"
               -device ivshmem-plain,memdev=page)
        samples=15
        if [[ $kind != witness ]]; then samples=5; fi
        if [[ $kind == delivery* ]]; then
            extra+=(-pidfile "$scratch/qemu.pid")
            # Publish the namespace-local pidfile path before launching QEMU.
            printf '%s\n' "$scratch/qemu.pid" > "$out/pidfile-location.txt"
        fi
        python3 "$here/watch-shared.py" "$scratch/witness.bin" "$out/shared.tsv" --samples "$samples" \
            > "$out/shared-monitor.log" 2>&1 &
        observer=$!
        ;;
    *) echo "Unknown trace workload: $kind" >&2; exit 2 ;;
esac
cmdline="console=ttyS0,115200 rdinit=/init panic=-1 loglevel=4 clocksource=$clock"
if [[ ${5:-} == periodic ]]; then
    [[ $kind == nsleep-lite ]]
    cmdline+=" nohz=off"
fi
{
    printf 'clocksource_request=%s\n' "$clock"
    printf 'qemu_version=%s\n' "$("$qemu" --version | head -1)"
    for name in kernel initramfs qemu shim; do
        case $name in kernel) path=$kernel;; initramfs) path=$image;; qemu) path=$qemu;; shim) path=$scratch/qemu-stamp.so;; esac
        printf '%s_sha256=%s\n' "$name" "$(sha256sum < "$path" | cut -d' ' -f1)"
    done
    echo "settings=$machine,kvm,Nehalem-v1,2-vcpus,1024MiB,no-nic,isa-debugcon-port-e9"
    if [[ $port == local ]]; then echo "variant=$variant"; fi
    printf 'workload=%s\n' "$kind"
    printf 'cmdline=%s\n' "$cmdline"
} > "$out/host-manifest.txt"
# QEMU logs each debugcon byte on the same synchronous path that handles the
# guest OUT instruction. Linux-only measurements do not need a TCP receiver.
marks="socket,id=marks,host=127.0.0.1,port=$port,server=on,wait=on,nodelay=on"
if [[ $port == local ]]; then marks="null,id=marks"; fi
timeout "${timeout_opts[@]}" -k 5s "$limit" env LD_PRELOAD="$scratch/qemu-stamp.so" \
    TIMERLAB_PORT_FILE="$scratch/port.bin" TIMERLAB_STAMPS="$scratch/raw.tsv" \
    "$qemu" -machine "$machine" -accel kvm -cpu Nehalem-v1 -smp 2 -m 1024M \
    -nic none -display none -monitor none -serial stdio -no-reboot -kernel "$kernel" \
    -initrd "$image" -append "$cmdline" \
    -chardev "$marks,logfile=$scratch/port.bin" \
    -device isa-debugcon,iobase=0xe9,chardev=marks "${extra[@]}" </dev/null > "$out/serial.log" 2>&1
cp "$scratch/raw.tsv" "$out/qemu-raw.tsv"
cp "$scratch/port.bin" "$out/port.bin"
python3 "$here/../scripts/read-serial.py" "$out/serial.log" "$out"
test "$(cat "$out/runner-exit.txt")" = 0
test "$(cat "$out/clocksource.txt")" = "$clock"
test "$(cat "$out/clocksource-after.txt")" = "$clock"
if [[ -n $observer ]]; then wait "$observer"; observer=; fi
