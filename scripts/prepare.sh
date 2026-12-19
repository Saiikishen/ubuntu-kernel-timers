#!/usr/bin/env bash
set -euo pipefail

lab=${LAB_DIR:-"$HOME/ubuntu-kernel-timers-lab"}
version=6.8.0-155.155
release=6.8.0-155-generic
downloads="$lab/downloads"
payload="$lab/ubuntu-packages"
mkdir -p "$downloads" "$payload" "$lab/baseline" "$lab/tools"
if [[ $(dpkg --print-architecture) != amd64 ]]; then
    echo "This lab uses Ubuntu amd64 packages." >&2
    exit 1
fi

# Use already-downloaded packages when possible. Check package metadata because
# the source package is all-architecture and apt may encode a version epoch.
extract_package() {
    local name=$1 dest=$2 pin=${3:-}
    local archive="" candidate request="$name"
    if [[ -n "$pin" ]]; then request="$name=$pin"; fi
    for candidate in "$downloads/${name}_"*.deb; do
        [[ -f "$candidate" ]] || continue
        [[ $(dpkg-deb -f "$candidate" Package) == "$name" ]] || continue
        if [[ -z "$pin" || $(dpkg-deb -f "$candidate" Version) == "$pin" ]]; then
            archive=$candidate
            break
        fi
    done
    if [[ -z "$archive" ]]; then
        (cd "$downloads" && apt-get download "$request")
        for candidate in "$downloads/${name}_"*.deb; do
            if [[ -f "$candidate" && ( -z "$pin" || $(dpkg-deb -f "$candidate" Version) == "$pin" ) ]]; then
                archive=$candidate
                break
            fi
        done
    fi
    if [[ -z "$archive" ]]; then echo "Missing $request" >&2; exit 1; fi
    local marker="$dest/.${archive##*/}.extracted"
    if [[ ! -f "$marker" ]]; then
        dpkg-deb -x "$archive" "$dest"
        touch "$marker"
    fi
}

extract_package "linux-image-$release" "$payload" "$version"
extract_package "linux-modules-$release" "$payload" "$version"
install -m 644 "$payload/boot/vmlinuz-$release" "$lab/baseline/vmlinuz"
install -m 644 "$payload/boot/config-$release" "$lab/baseline/config"

extract_package libelf-dev "$lab/tools"
extract_package cpio "$lab/tools"
if [[ ! -x "$lab/tools/usr/bin/cpio" && -x "$lab/tools/bin/cpio" ]]; then
    mkdir -p "$lab/tools/usr/bin"
    ln -sfn ../../bin/cpio "$lab/tools/usr/bin/cpio"
fi
export PATH="$lab/tools/usr/bin:$PATH"
if ! command -v rsync >/dev/null; then extract_package rsync "$lab/tools"; fi
# libelf-dev's linker symlink points at the runtime library, normally installed
# in a separate package on the host.
libdir="$lab/tools/usr/lib/$(gcc -print-multiarch)"
if [[ ! -e "$libdir/libelf.so" ]]; then
    libelf=$(gcc -print-file-name=libelf.so.1)
    [[ -f "$libelf" ]] || { echo "Host libelf.so.1 is required" >&2; exit 1; }
    ln -sfn "$(realpath "$libelf")" "$libdir/libelf.so.1"
fi

extract_package linux-source-6.8.0 "$payload" "$version"
marker="$lab/src/.lab-ubuntu-source-$version"
if [[ ! -f "$marker" ]]; then
    shopt -s nullglob
    archives=("$payload"/usr/src/linux-source-6.8.0/linux-source-6.8.0.tar.*)
    [[ ${#archives[@]} -eq 1 ]] || { echo "Cannot identify linux-source tarball" >&2; exit 1; }
    mkdir -p "$lab/src"
    tar -xf "${archives[0]}" --strip-components=1 -C "$lab/src"
    test -f "$lab/src/tools/testing/selftests/timers/Makefile"
    touch "$marker"
fi

make -j"${JOBS:-4}" -C "$lab/src/tools/testing/selftests" \
    TARGETS=timers FORCE_TARGETS=1 O="$lab/testbuild" KSFT_INSTALL_PATH="$lab/kselftest" install
test -s "$lab/kselftest/kselftest-list.txt"
printf 'Prepared %s and timers from Ubuntu linux-source %s\n' "$release" "$version"
