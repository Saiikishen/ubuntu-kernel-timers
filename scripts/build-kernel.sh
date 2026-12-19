#!/usr/bin/env bash
set -euo pipefail

lab=${LAB_DIR:-"$HOME/ubuntu-kernel-timers-lab"}
src="$lab/src"
out="$lab/kbuild"
jobs=${JOBS:-4}
test -f "$src/.lab-ubuntu-source-6.8.0-155.155" || {
    echo "Run scripts/prepare.sh to extract the matching Ubuntu kernel source." >&2
    exit 1
}
mkdir -p "$out"
export PATH="$lab/tools/usr/bin:$PATH"
export C_INCLUDE_PATH="$lab/tools/usr/include${C_INCLUDE_PATH:+:$C_INCLUDE_PATH}"
export LIBRARY_PATH="$lab/tools/usr/lib/$(gcc -print-multiarch)${LIBRARY_PATH:+:$LIBRARY_PATH}"
export PKG_CONFIG_PATH="$lab/tools/usr/lib/$(gcc -print-multiarch)/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"

build=(make -C "$src" O="$out" ARCH=x86_64)
config=(bash "$src/scripts/config" --file "$out/.config")
"${build[@]}" allnoconfig
# Build the interfaces used by the Ubuntu initramfs and default timers tests,
# and the QEMU PC's serial console, clock sources, interrupt controller and RTC.
symbols=(
    64BIT SMP X86_LOCAL_APIC X86_IO_APIC X86_TSC HPET_TIMER HPET
    HYPERVISOR_GUEST PARAVIRT KVM_GUEST PARAVIRT_CLOCK
    ACPI PCI PCI_MSI PNP PNPACPI
    PRINTK TTY SERIAL_8250 SERIAL_8250_CONSOLE UNIX98_PTYS
    BLK_DEV_INITRD RD_GZIP BINFMT_ELF BINFMT_SCRIPT
    DEVTMPFS DEVTMPFS_MOUNT PROC_FS SYSCTL PROC_SYSCTL SYSFS TMPFS SHMEM
    MULTIUSER SYSVIPC NET UNIX POSIX_MQUEUE
    POSIX_TIMERS HIGH_RES_TIMERS NO_HZ_IDLE FUTEX EPOLL TIMERFD
    SIGNALFD EVENTFD FHANDLE INOTIFY_USER ADVISE_SYSCALLS
    RTC_CLASS RTC_DRV_CMOS RTC_INTF_DEV RTC_INTF_SYSFS
    IKCONFIG IKCONFIG_PROC MAGIC_SYSRQ
)
args=()
for symbol in "${symbols[@]}"; do args+=(--enable "$symbol"); done
"${config[@]}" "${args[@]}" --set-val NR_CPUS 8 --enable KERNEL_GZIP \
    --set-str LOCALVERSION "-timerlab" --disable LOCALVERSION_AUTO
"${build[@]}" olddefconfig
# Check the resolved configuration after Kconfig applies dependency rules.
for symbol in 64BIT SERIAL_8250_CONSOLE BLK_DEV_INITRD RD_GZIP BINFMT_ELF BINFMT_SCRIPT \
              PROC_FS PROC_SYSCTL SYSFS DEVTMPFS TMPFS POSIX_TIMERS POSIX_MQUEUE HIGH_RES_TIMERS RTC_DRV_CMOS; do
    grep -Fxq "CONFIG_$symbol=y" "$out/.config" || {
        echo "Kernel configuration missing CONFIG_$symbol=y" >&2
        exit 1
    }
done
"${build[@]}" -j"$jobs" bzImage
printf 'Built %s (%s)\n' "$out/arch/x86/boot/bzImage" "$(cat "$out/include/config/kernel.release")"
