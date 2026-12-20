#!/bin/bash
# Guest PID 1 only. Never run this disposable initramfs script on the host.
[[ $$ == 1 && -f /mods/kvm-amd.ko.zst && -f /host/wsl-parent.txt ]] || exit 2
export PATH=/usr/local/bin:/usr/bin:/usr/sbin:/bin:/sbin LC_ALL=C HOME=/home/test
set -eu
mount -t devtmpfs devtmpfs /dev
exec </dev/console >/dev/console 2>&1
mount -t proc proc /proc
mount -t sysfs sysfs /sys
trap 'echo HOST_EXIT=$?; sync; sleep 1; echo b > /proc/sysrq-trigger' EXIT
ln -sfn /proc/self/fd /dev/fd
mkdir -p /dev/shm /host/runs
mount -t tmpfs tmpfs /dev/shm
chmod 1777 /tmp
uname -a
for mod in irqbypass ccp kvm kvm-amd; do
    if [[ -e /mods/$mod.ko.zst ]]; then insmod "/mods/$mod.ko.zst" || { dmesg | tail -22; exit 2; }; fi
done
ls -l /dev/kvm
chown 1000:1000 /dev/kvm /host/runs /home/test
cd /host
export LAB_DIR=/lab QEMU_BIN=/usr/local/bin/qemu-system-x86_64
asuser() { setpriv --reuid 1000 --regid 1000 --clear-groups --no-new-privs "$@"; }
asuser python3 -B -c 'import os,fcntl,platform; print(platform.release(),fcntl.ioctl(os.open("/dev/kvm",os.O_RDWR),0xae00,0))'
echo 1 > /proc/sys/kernel/printk
(
    while sleep 30; do
        echo "host uptime $(cut -d' ' -f1 /proc/uptime)"
        for f in /tmp/timerlab-*/port.bin; do
            if [[ -r $f ]]; then echo "$f $(wc -c < "$f")"; fi
        done
        for f in runs/*/*/timers.tap; do
            if [[ -f $f ]]; then echo "Completed $f"; fi
        done
    done
) &
watcher=$!
kind=$(cat /host/workload)
case $kind in
    oneshot) extra=(--compare) ;;
    nsleep) extra=() ;;
    *) exit 2 ;;
esac
asuser python3 -B timerlab.py run --host linux --workload "$kind" "${extra[@]}" --output "runs/$kind" || {
    for f in runs/"$kind"/*/*.log; do echo "$f"; tail -c 250 "$f"; done
    exit 2
}
cp wsl-parent.txt "runs/$kind/"
kill "$watcher" || true
du -sh runs/*
stty -F /dev/ttyS1 raw 115200
tar czf /tmp/run.tgz -C runs "$kind"
sha256sum /tmp/run.tgz
base64 /tmp/run.tgz >/dev/ttyS1
stty -F /dev/ttyS1 drain -echo
sleep 2
echo HOST_DONE
