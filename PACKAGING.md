# TimerLab on Ubuntu with APT

The [Debian prerelease](https://github.com/Saiikishen/ubuntu-kernel-timers/releases/tag/v1.1.0-dev.0) installs `/usr/bin/timerlab`. The code and bundled recordings live in `/usr/share/timerlab`. You can replay them without a VM, network connection or root privileges. The CLI version `1.1.0.dev0` maps to Debian version `1.1.0~dev0-1` so that a final 1.1.0 sorts after this preview.

For the prebuilt package, [download the installer](https://github.com/Saiikishen/ubuntu-kernel-timers/releases/download/v1.1.0-dev.0/timerlab_1.1.0.dev0-1_all.deb) and [its checksum](https://github.com/Saiikishen/ubuntu-kernel-timers/releases/download/v1.1.0-dev.0/timerlab_1.1.0.dev0-1_all.deb.sha256) and go to [Inspect and install](#inspect-and-install). The [installation study](results/packaging/README.md) records the test environment, exact digest and hardware prerequisites.

## Build as an ordinary user

To reproduce the published installer, use the tagged Git checkout on Ubuntu. The build reads the Git history for the trace archive, so use `git clone` instead of the GitHub source ZIP. A build from a newer `main` includes newer documentation and results and can have a different checksum. Debian's build checks require `build-essential` even for this Python package. Installing the prebuilt package for replay only requires Python.

```bash
sudo apt-get update
sudo apt-get install --no-install-recommends git build-essential dpkg-dev python3
git clone --depth 1 --branch v1.1.0-dev.0 https://github.com/Saiikishen/ubuntu-kernel-timers.git timerlab-preview
cd timerlab-preview
bash scripts/build-deb.sh
```

The helper stages the recordings from Git HEAD and the working copies of the tracked code and documentation. It uses a temporary Linux directory for permissions, even when the source is on a Windows drive under WSL. It never copies `runs/`, local kernel images or untracked recordings. The Debian rules check the application version and run the Python test suite. The package, SHA-256 checksum, build information and changes file appear in `dist/`.

## Inspect and install

For a GitHub download, start in the download folder. For a local build, change into `dist/`. GitHub replaced the `~` in the filename with a period. Both files have the same Debian version, and each checksum file names its corresponding installer. Compare the package digest with the [published test record](results/packaging/README.md). Stop if verification fails.

```bash
deb=./timerlab_1.1.0.dev0-1_all.deb
if [ ! -f "$deb" ]; then deb=./timerlab_1.1.0~dev0-1_all.deb; fi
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

Install a newer local package with APT. To replace the same build version, use `sudo apt-get install --reinstall "$deb"` with the filename selected above. Remove it with `sudo apt-get remove timerlab`. APT leaves user reports, source checkouts and prepared guest files in place.

This GitHub download installs a local package. It does not add an APT source or receive automatic updates from an Ubuntu archive.
