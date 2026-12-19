# Shared defaults for the VM and diagnostic launchers. Prefer the existing
# QEMU build when available, then a system installation on the WSL PATH.
lab=${LAB_DIR:-"$HOME/ubuntu-kernel-timers-lab"}
qemu=${QEMU_BIN:-"$HOME/qemu-dev/build/qemu-system-x86_64"}
if [[ -z ${QEMU_BIN:-} && ! -x $qemu ]] && command -v qemu-system-x86_64 >/dev/null; then
    qemu=$(command -v qemu-system-x86_64)
fi

# Stock-only measurements never need a second kernel. Preserve existing labs
# unless the caller selects an image explicitly.
custom_kernel_path() {
    local image=${CUSTOM_KERNEL:-}
    if [[ -z $image ]]; then
        image="$lab/kbuild/arch/x86/boot/bzImage"
        [[ -s $image ]] || image="$HOME/ubuntu-kernel-build-output/bzImage"
    fi
    if [[ ! -f $image || ! -r $image || ! -s $image ]]; then
        printf 'Cannot read comparison kernel %s. Set CUSTOM_KERNEL or pass --custom-kernel with a bzImage path.\n' "$image" >&2
        return 1
    fi
    printf '%s\n' "$image"
}
