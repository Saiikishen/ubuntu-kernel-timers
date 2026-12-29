# TimerLab on Ubuntu with APT

This local Debian package installs `/usr/bin/timerlab`. The code and published recordings live in `/usr/share/timerlab`. You can replay them without a VM, network connection or root privileges. The CLI version `1.1.0.dev0` maps to Debian version `1.1.0~dev0-1` so that a final 1.1.0 sorts after this preview.

## Build as an ordinary user

From the root of a Git checkout on Ubuntu, install any missing build prerequisites and build the binary package.

```bash
sudo apt-get install --no-install-recommends git make dpkg-dev python3
bash scripts/build-deb.sh
```

The helper stages the recordings from Git HEAD and the working copies of the tracked code and documentation. It uses a temporary Linux directory for permissions, even when the source is on a Windows drive under WSL. It never copies `runs/`, local kernel images or untracked recordings. The Debian rules check the application version and run the Python test suite. The package, SHA-256 checksum, build information and changes file appear in `dist/`.

## Inspect and install

From the checkout, run the following. If you received a prebuilt package, start in its directory and skip `cd dist`. Use a trusted copy of the checksum when verifying a download.

```bash
cd dist
deb=./timerlab_1.1.0~dev0-1_all.deb
sha256sum -c "$deb.sha256"
dpkg-deb --info "$deb"
apt-get -s install "$deb"
sudo apt-get install --no-install-recommends "$deb"
timerlab --version
timerlab doctor --offline
timerlab replay --full --fail-on-regression
```

APT enforces `python3 (>= 3.10)`. Offline replay uses the Python standard library. QEMU and the guest preparation tools are suggestions. This lets a local QEMU build satisfy live checks without installing a second emulator. There are no package install hooks that download guests, alter clocks, enable virtualisation or change group membership.

## Use the installed command

```bash
timerlab
timerlab regress --fail-on-regression
timerlab oneshot
timerlab analyze /usr/share/timerlab/results/stress
man timerlab
```

Runs are created in `$XDG_STATE_HOME/timerlab/runs` or `~/.local/state/timerlab/runs` by default. Use `--output` with a fresh directory to choose another location. Relative paths start in the calling directory. Read the saved report with `timerlab report DIRECTORY --json`. The checkout command keeps its original `runs/` default.

Some archived timer measurements failed. A successful replay reproduces those failures. The bundled nine-program comparison reports `NO_REGRESSION` because both kernels share the same two failures. Use `--fail-on-test` for a failing measurement or `--fail-on-regression` for a new regression. See [USAGE.md](USAGE.md) for exit codes.

## Test an installation

From the checkout root, run `python3 -B debian/test-installed.py` as a non-root user. It exercises the installed command in an isolated temporary home, checks the original measurements and verifies package files with `dpkg --verify`. It does not start a VM or write to existing runs.

## Optional live capture

On x86-64 Linux, use the [Linux host guide](LINUX.md) to prepare a guest. A compatible QEMU with KVM, readable guest assets and ordinary-user access to `/dev/kvm` are required. The local QEMU build under `~/qemu-dev/build` takes precedence over a system installation. You may also pass `--qemu-bin` and `--lab-dir`.

```bash
# Only if the images and timestamp shim are missing or need updating
bash /usr/share/timerlab/scripts/prepare-linux.sh
timerlab doctor --host linux
timerlab stress --check
```

Under WSL2, append `--allow-wsl` to live commands to label the run as a WSL control. A permission error on `/dev/kvm` affects live measurements only. Use a session authorised for KVM and run TimerLab as a regular user. For a paired run with a prebuilt second kernel, add `--compare --custom-kernel /absolute/path/to/bzImage`.

## Update or remove

Install a newer local package with APT. To replace the same build version after local edits, use `sudo apt-get install --reinstall ./timerlab_1.1.0~dev0-1_all.deb` in the package directory. Remove it with `sudo apt-get remove timerlab`. APT leaves user reports, source checkouts and prepared guest files in place.

The package is a local build. It is not in an Ubuntu archive and does not add an APT source.
