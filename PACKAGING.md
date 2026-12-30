# TimerLab on Ubuntu with APT

The [Debian prerelease](https://github.com/Saiikishen/ubuntu-kernel-timers/releases/tag/v1.1.0-dev.0) installs `/usr/bin/timerlab`. The code and bundled recordings live in `/usr/share/timerlab`. You can replay them without a VM, network connection or root privileges. The CLI version `1.1.0.dev0` maps to Debian version `1.1.0~dev0-1` so that a final 1.1.0 sorts after this preview.

For the prebuilt package, [download the installer](https://github.com/Saiikishen/ubuntu-kernel-timers/releases/download/v1.1.0-dev.0/timerlab_1.1.0.dev0-1_all.deb) and [its checksum](https://github.com/Saiikishen/ubuntu-kernel-timers/releases/download/v1.1.0-dev.0/timerlab_1.1.0.dev0-1_all.deb.sha256) and go to [Inspect and install](#inspect-and-install). The [installation study](results/packaging/README.md) records the test environment, exact digest and hardware prerequisites.

## Which version are you testing?

The downloadable `v1.1.0-dev.0` package predates the revised marker and regression checks. The development checkout still uses the same version string. Use the package digest and source commit to identify the build.

| Bundled test | Published prerelease | Current checkout or package built from it |
| --- | --- | --- |
| `timerlab replay --full --fail-on-regression` | `NO_REGRESSION`, exit 0 | `INCONCLUSIVE`, exit 3 for nine newly late one-shot waits |
| `timerlab regress --fail-on-regression` | `NO_REGRESSION`, exit 0 | `INCONCLUSIVE`, exit 3 for eleven newly late one-shot waits |

Full replay and standalone regression use two different pairs of archived boots. Both pairs have unchanged results for all nine programs. The new comparison also checks individual waits inside `set-timer-lat`. A single pair with new misses needs a repeat measurement. The [current screening rules](USAGE.md#check-for-kernel-regressions) explain this distinction.

## Build as an ordinary user

To reproduce the published installer, use the tagged Git checkout on Ubuntu. The build reads the Git history for the trace archive, so use `git clone` instead of the GitHub source ZIP. To test the latest committed changes, omit `--branch v1.1.0-dev.0` and use a clean checkout. The resulting package will have a different digest. Debian's build checks require `build-essential` even for this Python package. Installing the prebuilt package for replay only requires Python.

```bash
sudo apt-get update
sudo apt-get install --no-install-recommends git build-essential dpkg-dev python3
git clone --depth 1 --branch v1.1.0-dev.0 https://github.com/Saiikishen/ubuntu-kernel-timers.git timerlab-preview
cd timerlab-preview
bash scripts/build-deb.sh
```

The helper stages the recordings from Git HEAD and the working copies of the tracked code and documentation. It uses a temporary Linux directory for permissions, even when the source is on a Windows drive under WSL. It never copies `runs/`, local kernel images or untracked recordings. The Debian rules check the application version and run the Python test suite. The package, SHA-256 checksum, build information and changes file appear in `dist/`.

## Inspect and install

For a GitHub download, start in the download folder. For a local build, change into `dist/`. Keep the two builds in separate folders. GitHub replaced the `~` in the filename with a period. Each checksum file names its corresponding installer. Compare the published download's digest with the [test record](results/packaging/README.md). Stop if verification fails.

```bash
deb=./timerlab_1.1.0.dev0-1_all.deb
if [ ! -f "$deb" ]; then deb=./timerlab_1.1.0~dev0-1_all.deb; fi
sha256sum -c "$deb.sha256" &&
    dpkg-deb --info "$deb" &&
    apt-get -s install "$deb" &&
    sudo apt-get install --no-install-recommends "$deb"
```

If APT reports that this version is already installed and you intend to switch builds, follow [Update or remove](#update-or-remove) before testing. Then run these checks.

```bash
timerlab --version
timerlab doctor --offline
timerlab replay --full
```

APT enforces `python3 (>= 3.10)`. Offline replay uses the Python standard library. QEMU and the guest preparation tools are suggestions. This lets a local QEMU build satisfy live checks without installing a second emulator. There are no package install hooks that download guests, alter clocks, enable virtualisation or change group membership.

## Use the installed command

```bash
timerlab
timerlab regress
timerlab oneshot
timerlab analyze /usr/share/timerlab/results/stress
man timerlab
```

Runs are created in `$XDG_STATE_HOME/timerlab/runs` or `~/.local/state/timerlab/runs` by default. Use `--output` with a fresh directory to choose another location. Relative paths start in the calling directory. Read the saved report with `timerlab report DIRECTORY --json`. The checkout command keeps its original `runs/` default.

The commands above return 0 when analysis completes, even when historical measurements failed. To gate automation, add `--fail-on-test` for the primary measurement or `--fail-on-regression` for the comparison. Check the expected exit code for your build in the table above.

## Test an installation

Use the checkout that matches the installed package. For the public download, use the [test script from the tag](https://github.com/Saiikishen/ubuntu-kernel-timers/blob/v1.1.0-dev.0/debian/test-installed.py). For a current source build, use the [current test script](debian/test-installed.py). Their expected decisions and exit codes differ.

From that checkout's root, run `python3 -B debian/test-installed.py` as a non-root user. It exercises the installed command in an isolated temporary home, checks the original measurements and verifies package files with `dpkg --verify`. It does not start a VM or write to existing runs.

## Optional live capture

On x86-64 Linux, use the [Linux host guide](LINUX.md) to prepare a guest. A compatible QEMU with KVM, readable guest assets and ordinary-user access to `/dev/kvm` are required. The local QEMU build under `~/qemu-dev/build` takes precedence over a system installation. You may also pass `--qemu-bin` and `--lab-dir`.

For inner and outer one-shot markers, install a build from the current checkout and rebuild the guest image with its preparation script. The original prerelease records outer markers only. The [new Linux options](USAGE.md#linux-host-options) also require a current build.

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
