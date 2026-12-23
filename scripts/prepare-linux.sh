#!/usr/bin/env bash
# Pack the instrumented Linux/KVM workloads once per lab.
set -euo pipefail
cd "$(dirname "$0")/.."
export LAB_DIR=${LAB_DIR:-"$HOME/ubuntu-kernel-timers-lab"}
if [[ $EUID == 0 ]]; then
    echo 'Prepare the Linux lab as a regular user.' >&2
    exit 2
fi
if [[ ! -s $LAB_DIR/baseline/vmlinuz || ! -s $LAB_DIR/baseline/config ||
      ! -x $LAB_DIR/kselftest/run_kselftest.sh ||
      ! -s $LAB_DIR/src/tools/testing/selftests/timers/set-timer-lat.c ||
      ! -s $LAB_DIR/src/tools/testing/selftests/timers/nsleep-lat.c ]]; then
    bash scripts/prepare.sh
fi
dest=$LAB_DIR/trace
mkdir -p "$dest"
work=$(mktemp -d "$dest/linux.XXXXXXXX")
trap 'rm -f -- "$work"/{guest-oneshot.cpio.gz,guest-nsleep-lite.cpio.gz,guest-stress.cpio.gz,qemu-stamp.so}; rmdir "$work"' EXIT
gcc -O2 -Wall -Wextra -Werror -shared -fPIC trace/qemu-stamp.c -ldl -o "$work/qemu-stamp.so"
for kind in oneshot nsleep-lite stress; do
    TRACE_GUEST=$kind GUEST_IMAGE=$work/guest-$kind.cpio.gz bash scripts/pack-guest.sh
done
for name in guest-oneshot.cpio.gz guest-nsleep-lite.cpio.gz guest-stress.cpio.gz qemu-stamp.so; do
    mv -- "$work/$name" "$dest/$name"
done
echo "Linux guest images ready under $dest"
