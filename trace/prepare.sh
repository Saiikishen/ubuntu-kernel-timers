#!/bin/bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
source "$here/../scripts/lab-paths.sh"

fail() {
    printf 'Live capture: %s\n' "$*" >&2
    exit 1
}

prepare_nsleep() {
    local mode=$1 pair=${2:-}
    [[ -x $qemu ]] || fail "QEMU not found. Pass --qemu-bin with an absolute Linux path to qemu-system-x86_64."
    "$qemu" -machine help | grep -E '^pc-i440fx-10\.0[[:space:]]' >/dev/null ||
        fail "QEMU must support the pc-i440fx-10.0 machine"
    "$qemu" -accel help | grep -Fx kvm >/dev/null || fail "QEMU must support KVM"
    [[ -w . ]] || fail "the Linux user needs write access to the mounted checkout"
    for tool in python3 timeout sha256sum; do
        command -v "$tool" >/dev/null || fail "missing $tool in the WSL distribution"
    done
    python3 -B -c 'import fcntl, sys
if sys.version_info < (3,9):
    sys.exit("WSL Python 3.9 or newer is required")
with open("/dev/kvm", "r+b", buffering=0) as dev:
    if fcntl.ioctl(dev, 0xAE00) != 12:
        sys.exit("Unsupported KVM API version")' || fail "check Python 3.9+ and access to /dev/kvm"
    local source="$lab/src/tools/testing/selftests" image="$lab/trace/guest-nsleep.cpio.gz"
    local shim="$lab/trace/qemu-stamp.so" stamp="$lab/trace/.nsleep-inputs"
    for file in "$lab/baseline/vmlinuz" "$lab/baseline/config" "$lab/kselftest/run_kselftest.sh" \
                "$source/timers/nsleep-lat.c" "$source/kselftest.h"; do
        [[ -s $file ]] || fail "missing $file. Run bash scripts/prepare.sh in WSL or select an existing --lab-dir."
    done
    [[ -x $lab/kselftest/run_kselftest.sh ]] || fail "the installed kselftest runner needs execute permission"
    if [[ $pair == --require-pair ]]; then
        [[ -s $lab/guest.cpio.gz ]] || fail "missing $lab/guest.cpio.gz. Run bash scripts/pack-guest.sh in WSL."
        [[ -s $lab/kbuild/arch/x86/boot/bzImage ]] ||
            fail "missing the custom kernel. Run bash scripts/build-kernel.sh in WSL."
        echo "Comparison guest and custom kernel available."
    fi
    # Include file contents, not checkout timestamps, so clean clones can
    # share an existing lab. Verify the outputs too, including after a retry.
    local inputs digest
    inputs=(guest/init scripts/pack-guest.sh trace/prepare.sh trace/nsleep-build.py
            trace/nsleep-markers.h trace/nsleep-guest.sh trace/qemu-stamp.c
            "$source/timers/nsleep-lat.c" "$source/kselftest.h" "$lab/baseline/config")
    digest=$(sha256sum "${inputs[@]}" | sha256sum)
    if [[ -s $image && -s $shim && -s $stamp ]] &&
        { echo "$digest"; sha256sum "$image" "$shim"; } | cmp -s "$stamp" -; then
        echo "Verified cached nsleep guest and QEMU timestamp shim."
        return
    fi
    [[ -w $lab && ( ! -d $lab/trace || -w $lab/trace ) ]] || fail "the Linux user needs write access to $lab"
    for tool in gcc tar gzip find sort flock cmp; do
        command -v "$tool" >/dev/null || fail "install $tool in WSL to rebuild the trace image"
    done
    [[ -x $lab/tools/usr/bin/cpio ]] || command -v cpio >/dev/null || fail "install cpio or run bash scripts/prepare.sh"
    if [[ ! -s $lab/downloads/ubuntu-base-24.04.5-base-amd64.tar.gz ]]; then
        command -v curl >/dev/null || fail "install curl to download the pinned Ubuntu Base archive"
        echo "The pinned Ubuntu Base archive needs a download during preparation."
    fi
    if [[ $mode == --doctor ]]; then
        echo "Lab inputs available. The next run will build the nsleep guest and timestamp shim."
        return
    fi
    mkdir -p "$lab/trace"
    exec 9>"$lab/trace/.prepare.lock"
    flock -n 9 || fail "another process is preparing this lab"
    build=$(mktemp -d "$lab/trace/build.XXXXXXXX")
    trap 'rm -f -- "$build"/{qemu-stamp.so,guest.cpio.gz,inputs}; rmdir "$build"' EXIT
    gcc -O2 -Wall -Wextra -Werror -shared -fPIC "$here/qemu-stamp.c" -ldl -o "$build/qemu-stamp.so"
    TRACE_GUEST=nsleep GUEST_IMAGE="$build/guest.cpio.gz" bash "$here/../scripts/pack-guest.sh"
    mv "$build/qemu-stamp.so" "$shim"
    mv "$build/guest.cpio.gz" "$image"
    { echo "$digest"; sha256sum "$image" "$shim"; } > "$build/inputs"
    mv "$build/inputs" "$stamp"
    echo "Prepared nsleep guest and QEMU timestamp shim."
}

if [[ ${1:-} == --doctor || ${1:-} == --prepare ]]; then
    prepare_nsleep "$@"
    exit 0
fi
mkdir -p "$lab/trace"
gcc -O2 -Wall -Wextra -Werror -shared -fPIC "$here/qemu-stamp.c" -ldl \
    -o "$lab/trace/qemu-stamp.so"
TRACE_GUEST=1 GUEST_IMAGE="$lab/trace/guest.cpio.gz" bash "$here/../scripts/pack-guest.sh"
cp "$lab/trace/guest.cpio.gz" "$lab/trace/guest-witness.cpio.gz"
TRACE_GUEST=upstream GUEST_IMAGE="$lab/trace/guest-upstream.cpio.gz" bash "$here/../scripts/pack-guest.sh"
