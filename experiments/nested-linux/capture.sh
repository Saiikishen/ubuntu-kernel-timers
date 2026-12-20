#!/bin/bash
# Experiment helper for the original AMD WSL2 lab, separate from normal Linux runs.
set -euo pipefail
cd "$(dirname "$0")/../.."
case ${1:-} in oneshot|nsleep) kind=$1 ;; *) echo "Usage: bash $0 oneshot|nsleep [--pack-only]" >&2; exit 2 ;; esac
[[ $# == 1 || ( $# == 2 && $2 == --pack-only ) ]] || exit 2
[[ $EUID != 0 && $(uname -r) == *WSL2* && -w /dev/kvm && -e /usr/bin/python3.12 ]] || {
    echo "Expected non-root Ubuntu 24.04 WSL2 with KVM access." >&2
    exit 2
}
source scripts/lab-paths.sh
q=$qemu
cpio=$lab/tools/usr/bin/cpio
wk=experiments/nested-linux
d=$(mktemp -d /tmp/timerlab-host.XXXXXXXX)
trap 'rm -rf -- "$d"' EXIT
root=$d/fs
mkdir "$root"
echo "e77b6f10c2590cef872b33ee9f635a0e3fd1f57fb074c0e52b5c7f56147a0c86  $lab/downloads/ubuntu-base-24.04.5-base-amd64.tar.gz" | sha256sum -c -
tar --no-same-owner --exclude='dev/*' --exclude='./dev/*' -xzf "$lab/downloads/ubuntu-base-24.04.5-base-amd64.tar.gz" -C "$root"
mkdir -p "$root"/{dev,sys,proc,mods,host,run,tmp,home/test,lab/{trace,baseline,kbuild/arch/x86/boot},usr/local/{bin,share/qemu}}
cp "$lab"/trace/{guest-oneshot.cpio.gz,guest-nsleep-lite.cpio.gz,qemu-stamp.so} "$root/lab/trace/"
cp "$lab"/baseline/vmlinuz "$root/lab/baseline/"
if [[ $kind == oneshot ]]; then
    cp "$(custom_kernel_path)" "$root/lab/kbuild/arch/x86/boot/bzImage"
fi
cp "$q" "$root/usr/local/bin/qemu-system-x86_64"
cp -L "$HOME"/qemu-dev/build/qemu-bundle/usr/local/share/qemu/{bios*.bin,kvmvapic.bin,linuxboot*.bin,vgabios*.bin} "$root/usr/local/share/qemu/"
cp -a /usr/lib/python3.12 "$root/usr/lib"
cp -L /usr/bin/{python3,kmod,setpriv} "$root/usr/bin/"
ln -sf kmod "$root/usr/bin/insmod"
for file in $(ldd "$q" /usr/bin/{python3,kmod,setpriv} /usr/lib/python3.12/lib-dynload/*.so | awk '/=> \//{print $3}' | sort -u); do
    cp -L "$file" "$root/usr/lib/x86_64-linux-gnu/"
done
find "$lab/ubuntu-packages/lib/modules/6.8.0-155-generic/kernel" \( -name kvm.ko.zst -o -name irqbypass.ko.zst -o -name ccp.ko.zst -o -name kvm-amd.ko.zst \) -exec cp '{}' "$root/mods/" ';'
for mod in ccp kvm kvm-amd irqbypass; do test -s "$root/mods/$mod.ko.zst"; done
mkdir -p "$root/host"/{scripts,lab,trace}
cp timerlab.py "$root/host/"
cp lab/*.py "$root/host/lab/"
cp trace/*.{py,sh} "$root/host/trace/"
cp scripts/*.{py,sh} "$root/host/scripts/"
install -m 0755 "$wk/guest-init.sh" "$root/init"
uname -r > "$root/host/wsl-parent.txt"
echo "$kind" > "$root/host/workload"
(cd "$root"; find . -print0 | "$cpio" -o -0 --owner=0:0 -H newc --quiet | gzip -1) > "$d/host.gz"
if [[ ${2:-} == --pack-only ]]; then
    gzip -t "$d/host.gz"
    echo "Validated the compressed initramfs. No VM started."
    exit 0
fi
mkdir -p runs
run=$(mktemp -d "runs/nested-$kind.XXXXXXXX")
echo "Experiment folder: $run"
timeout -k 10 1350 "$q" -machine pc-i440fx-10.0 -accel kvm -cpu host -smp 6 -m 4096M \
    -nic none -display none -serial stdio -serial "file:$run/archive.b64" -monitor none -no-reboot \
    -kernel "$lab/baseline/vmlinuz" -initrd "$d/host.gz" \
    -append "console=ttyS0,115200 rdinit=/init panic=-1 loglevel=4" \
    </dev/null > "$run/console.log" 2>&1 || { tail -40 "$run/console.log"; exit 1; }
tail -40 "$run/console.log"
grep -a -q HOST_DONE "$run/console.log"
python3 -B "$wk/verify.py" "$run"
python3 -B timerlab.py analyze "$run/received/$kind" --output "$run/checked"
