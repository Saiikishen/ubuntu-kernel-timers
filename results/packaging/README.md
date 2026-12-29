# TimerLab Debian package verification

The [preview installer](https://github.com/Saiikishen/ubuntu-kernel-timers/releases/tag/v1.1.0-dev.0) was built from [commit c4cc6ed](https://github.com/Saiikishen/ubuntu-kernel-timers/commit/c4cc6ed3865d516611d7cf1b8a4302eed036fed0). A fresh checkout reproduced the tested file byte for byte on the same Ubuntu 24.04.4 LTS x86-64 environment under WSL2. The packaged data predates this installation study. Use a checkout of `main` to replay the four new boots below.

| Item | Recorded value |
| --- | --- |
| Local build | `timerlab_1.1.0~dev0-1_all.deb`, 36,437,904 bytes |
| GitHub download | [`timerlab_1.1.0.dev0-1_all.deb`](https://github.com/Saiikishen/ubuntu-kernel-timers/releases/download/v1.1.0-dev.0/timerlab_1.1.0.dev0-1_all.deb) and [checksum](https://github.com/Saiikishen/ubuntu-kernel-timers/releases/download/v1.1.0-dev.0/timerlab_1.1.0.dev0-1_all.deb.sha256) |
| SHA-256 | `8974fe3cd062ca73cdbc0cd1306f34437fcc51a82bbb90273a88bbfc744e6170` |
| Application | TimerLab 1.1.0.dev0, Python 3.12.3 |
| Build | [93 passing tests](build.log) and the [local build checksum](timerlab_1.1.0~dev0-1_all.deb.sha256) |
| Install and reinstall | [Installed CLI test log](installation-test.txt) and [test script](../../debian/test-installed.py) |

GitHub changed the `~` in the upload filename to a period. The two installers have identical bytes. Use the checksum file that matches the name on disk.

## What the installation checks cover

- APT selected Python 3 when planning against an empty temporary package database. On the real system, Python already satisfied the dependency. APT installed only TimerLab. The live checks used an existing local QEMU build.
- The installed command ran as an ordinary user outside the source tree. The test isolated its home and state directories, used a path containing spaces and rejected attempts to reuse an output directory or write under the installed data directory.
- Replay reconstructed 190 timers, including the seven expected historical clock failures. The full replay also covered 168 one-shot cases. The program comparison reported nine unchanged outcomes, including two shared failures. Reanalysis of the [prior stress archive](../stress/README.md) recovered 384 waits from 32 boots.
- After the final package was installed, `dpkg --verify timerlab` reported no file differences. Reanalysis reproduced all three reports from the live installation test byte for byte.

## Live test with the installed command

We ran one round under WSL2 with a stock `6.8.0-155-generic` guest and a custom `6.8.12-timerlab` guest, first at idle and then with both guest CPUs busy. Each pair ran concurrently with QEMU 11.1.50. The normal account lacked access to `/dev/kvm`. Only the test processes received the KVM group, with no persistent account or device permission changes.

```bash
timerlab stress --allow-wsl --compare --profiles cpu --repeat 1
```

| Kernel | Guest load | Waits | Maximum delay | Delays of 40 ms or more | Host confirmations |
| --- | --- | ---: | ---: | ---: | ---: |
| Stock | Idle | 12 | 2.246 ms | 0 | 12 |
| Stock | CPU | 12 | 1.950 ms | 0 | 12 |
| Custom | Idle | 12 | 4.636 ms | 0 | 12 |
| Custom | CPU | 12 | 3.725 ms | 0 | 12 |

All 48 one-second waits met the deadline criterion. The delay column measures excess time beyond one second. This single round checks the installed capture path. It cannot establish which kernel is faster or how either behaves on a native Linux host.

[Full report](installed-smoke/report.md) · [Offline chart](installed-smoke/report.html) · [JSON](installed-smoke/report.json) · [Capture plan](installed-smoke/stress-plan.json) · [Idle traces](installed-smoke/idle/) · [CPU traces](installed-smoke/cpu/)

## Replay this evidence

From the root of a current checkout, run the following without KVM or elevated privileges.

```bash
python3 -B timerlab.py analyze results/packaging/installed-smoke
```

If the package is installed, `timerlab analyze results/packaging/installed-smoke` reads the same directory. The serial archives, extracted guest results, worker counters, host clock pairs and marker data are preserved. The archive omits local launcher paths, temporary PID file locations and empty sampler logs.

See [the installation guide](../../PACKAGING.md) to build the tag or test a fresh installation.
