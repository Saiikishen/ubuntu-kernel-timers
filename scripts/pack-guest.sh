#!/usr/bin/env bash
# Create one Ubuntu userspace with one copy of the tests for both boots.
set -euo pipefail
project=$(cd "$(dirname "$0")/.." && pwd)
lab=${LAB_DIR:-"$HOME/ubuntu-kernel-timers-lab"}
image=${GUEST_IMAGE:-"$lab/guest.cpio.gz"}
downloads="$lab/downloads"
base=ubuntu-base-24.04.5-base-amd64.tar.gz
base_url=https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release
base_sha=e77b6f10c2590cef872b33ee9f635a0e3fd1f57fb074c0e52b5c7f56147a0c86
mkdir -p "$downloads"
if [[ ! -f "$downloads/$base" ]]; then
    curl -fL --retry 3 -o "$downloads/$base.part" "$base_url/$base"
    mv "$downloads/$base.part" "$downloads/$base"
fi
(cd "$downloads"; echo "$base_sha  $base" | sha256sum -c -)
test -x "$lab/kselftest/run_kselftest.sh"
rootfs=$(mktemp -d "$lab/guest-root.XXXXXXXX")
trap 'chmod -R u+w "$rootfs"; rm -rf -- "$rootfs"' EXIT
tar --no-same-owner --exclude='dev/*' --exclude='./dev/*' -xzf "$downloads/$base" -C "$rootfs"
mkdir -p "$rootfs"/{dev,proc,sys,boot} "$rootfs/opt/lab"
cp -a "$lab/kselftest" "$rootfs/opt/kselftest"
install -m 0755 "$project/guest/init" "$rootfs/init"
if [[ ${TRACE_GUEST:-0} == oneshot-native ]]; then
    install -m 0755 "$project/trace/oneshot-native.sh" "$rootfs/opt/lab/run-timers.sh"
    install -m 0755 "$project/trace/oneshot-native.sh" "$rootfs/opt/lab/oneshot-guest.sh"
    install -m 0755 "$project/trace/oneshot-activity.sh" "$rootfs/opt/lab/oneshot-activity.sh"
elif [[ ${TRACE_GUEST:-0} == oneshot-activity ]]; then
    python3 "$project/trace/oneshot-build.py" \
        "$lab/src/tools/testing/selftests/timers/set-timer-lat.c" "$rootfs/opt/lab/oneshot-traced"
    install -m 0755 "$project/trace/oneshot-guest.sh" "$rootfs/opt/lab/oneshot-guest.sh"
    install -m 0755 "$project/trace/oneshot-activity.sh" "$rootfs/opt/lab/run-timers.sh"
elif [[ ${TRACE_GUEST:-0} == oneshot || ${TRACE_GUEST:-0} == stress ]]; then
    python3 "$project/trace/oneshot-build.py" \
        "$lab/src/tools/testing/selftests/timers/set-timer-lat.c" "$rootfs/opt/lab/oneshot-traced"
    install -m 0755 "$project/trace/oneshot-guest.sh" "$rootfs/opt/lab/run-timers.sh"
    if [[ $TRACE_GUEST == stress ]]; then
        gcc -O2 -Wall -Wextra -Werror -pthread "$project/trace/stress-worker.c" -o "$rootfs/opt/lab/stress-worker"
        install -m 0755 "$project/trace/stress-guest.sh" "$rootfs/opt/lab/stress-guest.sh"
    fi
elif [[ ${TRACE_GUEST:-0} == nsleep || ${TRACE_GUEST:-0} == nsleep-lite ]]; then
    python3 "$project/trace/nsleep-build.py" \
        "$lab/src/tools/testing/selftests/timers/nsleep-lat.c" "$rootfs/opt/lab/nsleep-traced"
    install -m 0755 "$project/trace/$TRACE_GUEST-guest.sh" "$rootfs/opt/lab/run-timers.sh"
elif [[ ${TRACE_GUEST:-0} == 1 || ${TRACE_GUEST:-0} == upstream || ${TRACE_GUEST:-0} == delivery || ${TRACE_GUEST:-0} == delivery-program ]]; then
    if [[ $TRACE_GUEST != 1 ]]; then
        python3 "$project/trace/upstream-build.py" \
            "$lab/src/tools/testing/selftests/timers/set-timer-lat.c" "$rootfs/opt/lab/upstream-timer"
        if [[ $TRACE_GUEST == delivery* ]]; then touch "$rootfs/opt/lab/trace-delivery"; fi
        if [[ $TRACE_GUEST == delivery-program ]]; then touch "$rootfs/opt/lab/trace-program"; fi
    else
        gcc -O2 -std=gnu11 -Wall -Wextra -Werror "$project/trace/periodic.c" \
            -lrt -o "$rootfs/opt/lab/periodic"
    fi
    install -m 0755 "$project/trace/guest-trace.sh" "$rootfs/opt/lab/run-timers.sh"
else
    install -m 0755 "$project/scripts/run-timers.sh" "$rootfs/opt/lab/run-timers.sh"
fi
install -m 0644 "$lab/baseline/config" "$rootfs/boot/config-6.8.0-155-generic"
echo 'Ubuntu linux-source-6.8.0 6.8.0-155.155' > "$rootfs/opt/lab/source-id"
cpio="$lab/tools/usr/bin/cpio"
if [[ ! -x "$cpio" ]]; then cpio=$(command -v cpio); fi
(cd "$rootfs"; find . -print0 | LC_ALL=C sort -z |
    "$cpio" --null --create --format=newc --quiet --owner=0:0 | gzip -1) > "$rootfs.cpio.gz"
mv -- "$rootfs.cpio.gz" "$image"
sha256sum "$image"
