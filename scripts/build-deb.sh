#!/usr/bin/env bash
# Use Linux storage for permissions and avoid packaging runs or untracked captures.
set -euo pipefail
umask 022
cd "$(dirname "$0")/.."
if (( EUID == 0 )); then
    echo "Build as an ordinary user. Only APT installation needs root." >&2
    exit 2
fi
for tool in git dpkg-buildpackage dpkg-checkbuilddeps dpkg-deb python3 make; do
    command -v "$tool" >/dev/null || { echo "Missing build command: $tool" >&2; exit 2; }
done
dpkg-checkbuilddeps
tmp=$(mktemp -d "${TMPDIR:-/tmp}/timerlab-deb.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
src=$tmp/timerlab
mkdir "$src"
echo "Copying tracked inputs into an isolated build tree..."
# Data is always the published Git snapshot. Read the working copies of
# tracked code and documentation so changes can be tested before committing.
git archive --format=tar HEAD -- results | tar -xf - -C "$src"
git ls-files -z -- timerlab.py lab scripts trace guest tests experiments/clock-review '*.md' ':!results/**' ':!debian/**' ':!PACKAGING.md' ':!scripts/build-deb.sh' |
    tar -cf - --no-recursion --null -T - | tar -xf - -C "$src"
install -m 0644 PACKAGING.md "$src/"
mkdir -p "$src/debian/source"
for input in changelog control copyright rules source/format check-version.py launcher timerlab.1; do
    install -m 0644 "debian/$input" "$src/debian/$input"
done
chmod 0755 "$src/debian/rules"
(cd "$src" && dpkg-buildpackage -us -uc -b)
mkdir -p dist
for f in "$tmp"/timerlab_*_all.deb "$tmp"/timerlab_*.changes "$tmp"/timerlab_*.buildinfo; do
    install -m 0644 "$f" dist/
done
(cd dist && for f in "$tmp"/timerlab_*_all.deb; do
    sha256sum "${f##*/}" | tee "${f##*/}.sha256"
done)
