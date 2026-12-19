#!/bin/bash
# Check only the WSL facilities used by the traced nsleep capture. Builds
# and QEMU run as the distro user, with the same group as a real trial.
set -euo pipefail
mode=${1:?doctor or prepare}
user=${2:?WSL account}
fail() {
    printf 'Live capture: %s\n' "$*" >&2
    exit 1
}

[[ $(uname -m) == x86_64 ]] || fail "requires x86-64 WSL2 and the x86 KVM timer tracepoints"
[[ -c /dev/kvm ]] || fail "missing /dev/kvm. Enable nested virtualization in WSL2."
getent group kvm >/dev/null || fail "the distro needs the kvm group for access to /dev/kvm"
root=/sys/kernel/tracing
[[ -w $root/instances && -e $root/options/hash-ptr ]] ||
    fail "requires tracefs at $root with private instances and hash-ptr"
grep -qw mono_raw "$root/trace_clock" || fail "host ftrace needs the mono_raw trace clock"
events=(signal/signal_generate timer/hrtimer_start timer/hrtimer_expire_entry
        kvm/kvm_inj_virq kvm/kvm_hv_timer_state kvm/kvm_pio kvm/kvm_apic kvm/kvm_msr)
for event in "${events[@]}"; do
    [[ -e $root/events/$event/filter ]] || fail "the host kernel lacks the $event tracepoint filter"
done
sections=/sys/module/kvm/sections
[[ -r $sections/.text && -r $sections/.rodata ]] ||
    fail "the WSL kernel must expose KVM module section bounds in $sections"
read -r low < "$sections/.text"
read -r high < "$sections/.rodata"
[[ $low =~ ^0x[[:xdigit:]]+$ && $high =~ ^0x[[:xdigit:]]+$ && $low < $high ]] ||
    fail "KVM section bounds are masked or unavailable for tracing"
printf 'WSL kernel %s, KVM and host tracing available\n' "$(uname -r)"
exec runuser -u "$user" -G kvm -- bash trace/prepare.sh "--$mode" "${3:-}"
