# TimerLab usage

## Reproduce a result without a VM

Use a fresh checkout with Python 3.10 or newer. The examples use `python`. Substitute `python3` on Linux as needed.

```sh
git clone https://github.com/Saiikishen/ubuntu-kernel-timers.git
cd ubuntu-kernel-timers
python timerlab.py
```

This is equivalent to `python timerlab.py replay`. The command prints the destination immediately and writes a Markdown report, JSON summary, input copies and recalculated tables. Each run gets a new directory. An explicit `--output` must also be new. The runner protects the bundled `results/` directory.

| Command | What it does |
| --- | --- |
| `python timerlab.py doctor --offline` | Check that key inputs exist. Replay performs the full analysis. |
| `python timerlab.py oneshot` | Rebuild the paired one-shot study, controls and offline HTML explorer. |
| `python timerlab.py replay --full` | Also regenerate the repeat, signal, KVM delivery, tick control and Windows history tables. The one-shot study has its own reports under `oneshot/`. Existing PNG figures are illustrations. |
| `python timerlab.py analyze results/v1-live --output runs/check` | Recompute a simultaneous capture from the release test. Also accepts a previous run directory or a traced `nsleep` trial with KVM and Windows markers. |
| `python timerlab.py report runs/check` | Print a saved report. Add `--json` for the machine-readable version. |
| `python -B -m unittest discover -s tests -v` | Run the offline regression suite. |

The historical sleep study uses the two complete trials, `rep1` and `rep2-repeat`. The interrupted `rep2` remains in the repository for inspection. The original clock-offset study ran on another WSL boot. Its events cannot explain individual sleeps in the earlier trace. For simultaneous evidence use [the release capture](results/v1-live/report.md).

## Inspect one-shot timers

The v1.1 development command reads a directory of paired captures, a single pair containing `pair.txt`, or the bundled study when no path is given. It works offline and copies inputs into a new directory before running the analyzers. Use the [paired collector](ONE-SHOT.md#reproduce) for new VM measurements.

```sh
python timerlab.py oneshot --output runs/study
python timerlab.py report runs/study --json
python timerlab.py oneshot results/oneshot/03 --output runs/pair-03
```

- Open `runs/study/report.html` in a browser. Filter the 168 marked timers by pair, idle tick setting, clock, mode or finding. Click a dot to locate its row, then expand the finding to inspect the RAW time bounds and any host clock estimate. Pair 03 has 24 passing measurements with the periodic idle tick enabled. Pair 07 has 13 failures without a KVM trace.
- Read `report.md` for the original-binary and stock activity controls. They have separate tables because their instrumentation differs. They do not enter the paired chart. The setting `nohz=off` concerns the guest tick during idle. The study excludes the selftest's separate `PERIODIC` timer cases.
- Use `report.json` for the `paired` totals, `controls` and per-timer `evidence`. Match an entry to `cases.tsv` by pair, guest, clock and mode (`flags` in the table). All fields ending in `_ns` use nanoseconds. A missing estimate is null.
- Run `python timerlab.py oneshot runs/study` to regenerate the study from its copied inputs. To reanalyze a full replay, use `python timerlab.py analyze <full-run-directory>`. It rebuilds the sleep analysis and any nested one-shot study. Use `replay --full` to rebuild the remaining historical studies.

### How TimerLab weighs the evidence

One-shot latency fails at **40 ms or more**. The raw clock bounds use the before and after timestamps at both serial markers. TimerLab subtracts one second from the shortest and longest possible elapsed intervals. If the bounds straddle the limit, the host measurement is uncertain. The raw interval includes marker overhead.

A failed case receives `host_clock_stretch` only when the RAW lower bound also fails, the host trace yields one timer candidate, and the reconstructed delay also fails. Subtracting the estimated extra time from the slow host countdown must make **both** the observed and reconstructed delays pass. Other failures receive `inconclusive` with a reason. `within_limit` describes the guest verdict. The separate `external` field records whether the host agrees.

For `nsleep-lat`, see `trials[].diagnosis` in the main JSON report. The test fails a group **above** 40 ms mean excess. TimerLab requires a failing RAW lower bound and Windows receipt mean, ten linked one-second countdowns and the same threshold check on the means. These calculations hold other delays fixed. They cannot identify a single kernel option or establish why a host clock changed.

## Run a live measurement

The [Linux backend](LINUX.md) runs directly on an x86-64 Linux/KVM host. Use `python3 timerlab.py run --host linux` on a prepared machine. It measures one-shot and sleep delays against Linux RAW time, with optional paired guests. Its report and failure criteria are described in the Linux guide. The instructions below apply to the Windows backend.

The Windows setup uses Windows Python 3.10+, an x86-64 Ubuntu WSL2 distribution, a non-root login, KVM nesting and a checkout on a Windows drive visible from WSL. It needs Linux Python, QEMU with KVM and the `pc-i440fx-10.0` machine, and the lab's pinned Ubuntu kernel and selftests. The [original build instructions](README.md#reproduce-the-experiment) list dependencies.

On a new machine, prepare the Linux inputs once in Ubuntu from the mounted checkout. Preparation downloads packages if missing. Their availability depends on the configured Ubuntu repositories. Keep the lab on the Linux filesystem.

```bash
bash scripts/prepare.sh
```

The default measurement uses only Ubuntu's packaged kernel. An existing lab can be reused across clean checkouts. From **PowerShell**, one command runs the measured experiment.

```powershell
python timerlab.py run
```

1. Check the Linux user, QEMU, KVM API, kernel tracing facilities and cached lab files. Use `python timerlab.py doctor` to perform just the preliminary checks.
2. Verify the cached guest image and timestamp shim, rebuilding them as needed. A missing Ubuntu Base archive requires a download.
3. Start private WSL tracing and clock observers, boot the packaged Ubuntu kernel and collect the instrumented upstream `nsleep-lat` test. Windows receives marker timestamps through localhost. The isolated VM has no network interface or persistent disk.
4. Stop the observers, validate trace completeness and align guest timers with the programmed host deadlines. Results appear under `runs/` in a few minutes on the tested system.

| Live option | Purpose |
| --- | --- |
| `--compare` | First boot the stock and custom kernels with the same uninstrumented guest, run both nine-program suites and generate `comparison.md`. The subsequent traced boot uses the stock kernel. Allow roughly 20 additional minutes on the original machine. |
| `--custom-kernel /absolute/path/to/bzImage` | Select a prebuilt comparison kernel in WSL. Requires `--compare`. Available on the current main branch after v1.0.0. |
| `--minimal` | Keep guest, KVM and Windows marker capture, skipping separate WSL tick writer, Hyper-V, Windows wall-clock and NTP observers. |
| `--distro Ubuntu --linux-user USER` | Override the default distribution and its Linux login. |
| `--lab-dir /absolute/path` | Override the default Linux lab at `~/ubuntu-kernel-timers-lab`. |
| `--qemu-bin /absolute/path` | Override the QEMU binary. The launcher tries the local build at `~/qemu-dev/build/qemu-system-x86_64`, then the WSL system path. |

The same configuration options work with `doctor`. Use a new path inside the checkout for live `--output`. Avoid overlapping live sessions so the VMs do not compete for CPU time.

### Select a comparison kernel

For `--compare`, run `bash scripts/pack-guest.sh` once from the TimerLab checkout in Ubuntu. Supply a trusted x86-64 image with support for the lab's gzip initramfs, serial console, timers and `/proc/config.gz`. The [separate kernel builder](https://github.com/Saiikishen/ubuntu-kernel-build) produces a compatible image. TimerLab records the SHA-256 of the image it boots.

From PowerShell, substitute the absolute Linux path in both commands.

```powershell
python timerlab.py doctor --compare --custom-kernel /home/USER/ubuntu-kernel-build-output/bzImage
python timerlab.py run --compare --custom-kernel /home/USER/ubuntu-kernel-build-output/bzImage
```

For direct Bash launchers, use `CUSTOM_KERNEL` instead. An explicit missing or unreadable image fails the check. With no override, TimerLab first looks for the original lab image at `$LAB_DIR/kbuild/arch/x86/boot/bzImage` (default lab `~/ubuntu-kernel-timers-lab`), then checks `~/ubuntu-kernel-build-output/bzImage`. The archived comparisons keep their original image hashes.

### Host requirements and scope

WSL root access is used for private tracefs instances, temporary kprobes and device access. The build and VM run as the selected non-root account with the KVM group. Use trusted source and a development host. The observers read the current time settings. They do not set the host clock or restart synchronization services.

The host must expose the KVM module section bounds and required tracepoints. Full monitoring also uses `/dev/ptp_hyperv` and kernel probe support. Private Hyper-V field probes are enabled only on the verified `6.6.87.2-microsoft-standard-WSL2` release. Other builds still require compatible public events and probe targets. Ubuntu NTP metadata is collected when systemd-timesyncd is active. The tool does not send its own NTP queries during this run.

If a monitor is unavailable, inspect the named log and retry with `--minimal`. Incomplete captures remain available for debugging. Live logs can include host paths, kernel builder names, server names or identifiers. Review them before publishing. `runs/` is ignored by Git.

## Read the verdict

- **Exit 0** means the command completed, including diagnoses of kernel failures. **Exit 2** indicates usage, capture or analysis failure. The separate suite results are in `comparison.md`.
- **Exit 1** with `--fail-on-test` means an included one-shot latency check failed for `oneshot`, including the separate controls if present. Linux captures and their reanalysis count failures in either selected workload. For historical `replay` and Windows captures, exit 1 tracks the traced `nsleep-lat` verdict only. The nested one-shot status in a full replay is independent.
- The test checks the mean excess of ten sleeps against a strict 40 ms bound. Clock verdicts include all attempted lengths. The reconstruction table covers one-second groups only. A failing relative group can stop a clock before its absolute group runs.
- A host timer match and a uniquely attributed interrupt are different measurements. The reconstruction uses matched host deadlines, guest timing and measured test overhead. Only groups with all ten final timers count toward agreement. This is a consistency check on the same trace.
- The external check compares the WSL RAW lower bound and Windows receipt mean with 40 ms. Transport and instrumentation add uncertainty. Tick writes may reapply an existing setting. A quiet, complete interval reports zero events. Missing boundaries, lost events or incompatible boot IDs invalidate a trace.
- Each study has a deeper guide covering [repeat runs](REPEATS.md), [guest wakeups](TRACING.md), [KVM delivery](HOST-DELIVERY.md), [tick adjustments](TICK-NSLEEP.md), [clock offsets](CLOCK-OFFSET.md), [Windows history](WINDOWS-NTP.md) and [one-shot timer controls](ONE-SHOT.md).
