# Shared defaults for the VM and diagnostic launchers. Prefer the existing
# QEMU build when available, then a system installation on the WSL PATH.
lab=${LAB_DIR:-"$HOME/ubuntu-kernel-timers-lab"}
qemu=${QEMU_BIN:-"$HOME/qemu-dev/build/qemu-system-x86_64"}
if [[ -z ${QEMU_BIN:-} && ! -x $qemu ]] && command -v qemu-system-x86_64 >/dev/null; then
    qemu=$(command -v qemu-system-x86_64)
fi
