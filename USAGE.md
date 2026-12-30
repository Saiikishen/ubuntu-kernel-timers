# TimerLab usage

## Reproduce a result without a VM

Use a fresh checkout with Python 3.10 or newer. The examples use `python`. Substitute `python3` on Linux as needed.

```sh
git clone https://github.com/Saiikishen/ubuntu-kernel-timers.git
cd ubuntu-kernel-timers
python timerlab.py
```

This is equivalent to `python timerlab.py replay`. The command prints the destination immediately and writes a Markdown report, JSON summary, input copies and recalculated tables. Each run gets a new directory. An explicit `--output` must also be new. The runner protects the bundled `results/` directory.

For a full offline replay from the current checkout, run

```sh
python timerlab.py replay --full --output runs/full
python timerlab.py report runs/full/regression
python timerlab.py report runs/full/oneshot --json
```

The archived sleep test reports `FAIL`. The separate regression check reports `INCONCLUSIVE`. Both are expected results from the recorded guest data. With no exit flag, a successful replay returns 0. See [the package guide](PACKAGING.md) for the older Debian prerelease's behaviour.

| Command | What it does |
| --- | --- |
| `python timerlab.py doctor --offline` | Check that key inputs exist. Replay performs the full analysis. |
| `python timerlab.py regress` | Compare the bundled stock and custom timer suites. Supply a raw comparison directory to check another pair. |
| `python timerlab.py analyze results/stress` | Rebuild the [guest load study](STRESS.md) from the idle, CPU, memory and file I/O captures. |
| `python timerlab.py oneshot` | Rebuild the paired one-shot study, controls and offline HTML explorer. |
| `python timerlab.py replay --full` | Also regenerate the repeat, signal, KVM delivery, tick control and Windows history tables. The one-shot study has its own reports under `oneshot/`. Existing PNG figures are illustrations. |
| `python timerlab.py analyze results/v1-live --output runs/check` | Recompute a simultaneous capture from the release test. Also accepts a previous run directory or a traced `nsleep` trial with KVM and Windows markers. |
| `python timerlab.py report runs/check` | Print a saved report. Add `--json` for the machine-readable version. |
| `python -B -m unittest discover -s tests -v` | Run the offline regression suite. |

The historical sleep study uses the two complete trials, `rep1` and `rep2-repeat`. The interrupted `rep2` remains in the repository for inspection. The original clock-offset study ran on another WSL boot. Its events cannot explain individual sleeps in the earlier trace. For simultaneous evidence use [the release capture](results/v1-live/report.md).

## Check for kernel regressions

The stock kernel is the baseline. The custom kernel is the candidate. When a comparison includes the full timer suite or paired Linux one-shot waits, `run --compare`, `analyze` and `replay` add a `regression` section to the main JSON report and write `regression/report.md` and `regression/report.json`. The main test verdict stays independent. Use `regress` for a standalone report from the original captures. It ignores cached verdicts and writes to a new directory.

```sh
python timerlab.py regress results/v1-comparison
python timerlab.py regress results/regression/default
python timerlab.py regress results/regression/periodic
```

**Functional comparison.** Windows `run --compare` and archived suite pairs use the nine top-level TAP outcomes. TimerLab checks the boot identities, kernel images, guest settings, clocksource, QEMU and test binaries. A pass becoming a failure or timeout, or a failure becoming a timeout, triggers a regression. Shared failures remain visible. Lost coverage can make the result inconclusive.

The suite JSON records the program comparison in `program_status` and the overall decision in `status`. A newly late one-shot wait inside `set-timer-lat` blocks a clean result even if a different case recovers. One paired boot cannot establish repeatability, so those new misses yield `INCONCLUSIVE` unless a program regression already establishes `REGRESSION`. In the [default `regress` pair](results/regression/suite/report.md) all nine top-level results match, but misses rise from 1/12 to 12/12. The older pair bundled with `replay` goes from 0/12 to 9/12. These are separate captures.

**Latency comparison.** The [Linux backend](LINUX.md) pairs one-shot waits by round, clock and mode. The [two historical comparisons](results/regression/README.md) each span three rounds. Neither probe recorded inner markers, so none of the 36 pairs per setting can establish a bounded latency change. Both reports are `INCONCLUSIVE`. The [earlier host study](results/linux-kvm/README.md) used single rounds. To test new kernels, rebuild the guest probe using the current checkout and run the following on a prepared Linux/KVM host. Add `--allow-wsl` only for an explicitly labelled WSL control. The account needs access to `/dev/kvm`.

```sh
python3 timerlab.py run --host linux --compare --workload oneshot --repeat 3 --output runs/paired
python3 timerlab.py report runs/paired/regression --json
python3 timerlab.py regress runs/paired --delta-ms 10 --output runs/alternate-threshold
```

1. Subtract the stock delay from the custom delay for the same wait. A new miss at the 40 ms limit or an increase of at least **2 ms** counts as a slowdown. Apply the reverse rule for an improvement. A shift from 2.3 to 5.3 ms can therefore count even when both timers pass. Use `regress --delta-ms N` with a positive integer to change the minimum shift. The selftest limit stays fixed.
2. Require the inner marker intervals to overlap in host RAW time. The host bounds must support both guest verdicts. Without a deadline crossing, the complete RAW difference interval must also fall in the same change category as the guest delta.
3. Exclude unstable clock intervals. Both adjusted rates must be within `min(5, delta_ms / 2)` ms per RAW second of 1,000 and of each other. This sets a tolerance of 1 ms per RAW second by default. Every exclusion remains in the JSON evidence.
4. Require at least three paired rounds. For each clock and mode, at least two thirds of **all** rounds must support the same classification. Excluded rounds remain in the denominator. A minority of eligible slowdowns or any newly missed deadline, including one in an excluded pair, blocks a clean result. A repeatable regression in any case triggers the overall alert. Otherwise, any unresolved case makes the result inconclusive. Reported medians include excluded observations.

This is a repeatability check. It does not establish statistical significance or identify a causal kernel change. Review even isolated deadline misses when they matter to the workload. Keep different guest tick settings and different hosts in separate runs.

### Use a comparison in automation

Add `--fail-on-regression` to `regress`, `replay`, a paired `analyze` or `run --compare`. Linux capture defaults to three rounds with this flag. Choose either this flag or `--fail-on-test`. Without either flag, a completed report exits successfully.

Both commands below **return 3** on the current bundled recordings. CI checks for that exact outcome when testing the replay itself. A new comparison should treat 3 as a request for review.

```sh
python timerlab.py replay --full --fail-on-regression
python timerlab.py regress --fail-on-regression
```

| Exit with `--fail-on-regression` | Meaning |
| ---: | --- |
| 0 | `NO_REGRESSION` within the reported scope. Shared test failures can remain. |
| 1 | `REGRESSION` detected. Inspect the affected program or clock and mode. |
| 2 | Invalid arguments, failed capture, incomplete data or incompatible inputs. |
| 3 | `INCONCLUSIVE`. Check newly late waits, lost coverage, missing inner markers and clock exclusions. |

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

One-shot latency fails at **40 ms or more**. The updated probe emits two markers outside the guest clock reads and two inside. The outer pair gives an upper bound on elapsed host RAW time. The inner pair gives a lower bound. TimerLab includes QEMU write uncertainty in both bounds and subtracts the requested one second to report excess delay. If the bounds straddle the limit, the host measurement is uncertain.

Legacy recordings have only outer markers. A short interval can confirm a pass, but a long one can include vCPU preemption outside the guest clock reads. The lower bound is then null. All 168 timers in the historical paired study use this format.

A failed case receives `host_clock_stretch` only when the RAW lower bound also fails, the host trace yields one timer candidate and the reconstructed delay also fails. Subtracting the estimated extra time from the slow host countdown must leave **both** the observed and reconstructed delays in `[0, 40)` ms. A negative residual indicates that the estimate overshot the delay. Other failures receive `inconclusive` with a reason. `within_limit` describes the guest verdict. The separate `external` field records whether the host agrees.

For `nsleep-lat`, see `trials[].diagnosis` in a traced Windows run or replay. This upstream test fails a group **above** 40 ms mean excess, so exactly 40 ms passes. Relative sleep markers lie inside the timed loop. Absolute sleep markers enclose each measurement and give only an upper bound. A clock-stretch diagnosis requires a failing RAW lower bound and Windows receipt mean, ten linked one-second countdowns, a failing reconstruction and residual means in `[0, 40]` ms. These calculations hold other delays fixed. They cannot identify a single kernel option or establish why a host clock changed.

## Run a live measurement

To compare one-shot timers under CPU, memory and file I/O load, use [`timerlab.py stress`](STRESS.md). It includes a fresh idle control in each round. Add `--compare` to measure both kernels.

### Linux host options

The [Linux backend](LINUX.md) runs on x86-64 Linux/KVM. From a prepared host, use `python3 timerlab.py doctor --host linux` to check prerequisites and `python3 timerlab.py run --host linux` to measure one-shot and sleep delays. Both commands accept these options. Under WSL2, add `--allow-wsl` to label the run as a WSL control.

| Option | Effect |
| --- | --- |
| `--workload oneshot --shots-only` | Skip the selftest's periodic timer cases and measure just the 12 one-shot waits. Without `--shots-only`, the one-shot probe also runs the periodic cases. Only one-shot waits enter the latency comparison. |
| `--nohz-off` | Set `nohz=off` so the guest tick keeps running during idle. The older alias `--periodic` selects the same idle tick policy. Neither switch selects a timer workload. |
| `--compare --pair-nsleep` | Run `nsleep` on both guests when the workload is `nsleep` or `both`. Both kernels need `CONFIG_X86_IOPL_IOPERM=y` for the port marker probe. With `--workload both --compare` alone, sleep runs only on stock. A sleep-only pair supports `--fail-on-test` but has no latency regression gate. |
| `--pin-cpus 2,4:8,10` | Restrict each QEMU process to a separate host CPU set with `taskset`. Select at least two available logical CPUs per guest, with no overlap. Use one set for a single guest. Paired guests swap sets on even rounds. |

For example, inspect the current CPU allowance and replace the example IDs with CPUs available to this process. Process affinity does not reserve CPUs or guarantee a separate physical core for each vCPU.

```sh
taskset -pc $$
python3 timerlab.py doctor --host linux --compare --workload oneshot --shots-only --pin-cpus 2,4:8,10
python3 timerlab.py run --host linux --compare --workload oneshot --shots-only --pin-cpus 2,4:8,10 --repeat 3
```

### Windows host options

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
- **Exit 3** with `--fail-on-test` applies to Linux captures and their reanalysis when only marker-sensitive sleep failures remain. A relative loop is inconclusive if its ten inner sleep calls average at most 40 ms of excess or subtracting the measured marker cost brings the mean within that limit. The report preserves the original probe failure. A separate definite failure takes precedence and returns 1. With `--fail-on-regression`, exit 3 instead identifies an inconclusive comparison.
- The sleep test checks the mean excess of ten sleeps against a strict 40 ms bound. Clock verdicts include all attempted lengths. The reconstruction table covers one-second groups only. A failing relative group can stop a clock before its absolute group runs.
- A host timer match and a uniquely attributed interrupt are different measurements. The reconstruction uses matched host deadlines, guest timing and measured test overhead. Only groups with all ten final timers count toward agreement. This is a consistency check on the same trace.
- For traced relative sleep groups, the external check compares the WSL RAW lower bound and Windows receipt mean with 40 ms. Transport and instrumentation add uncertainty. Tick writes may reapply an existing setting. A quiet, complete interval reports zero events. Missing boundaries, lost events or incompatible boot IDs invalidate a trace.
- Each study has a deeper guide covering [repeat runs](REPEATS.md), [guest wakeups](TRACING.md), [KVM delivery](HOST-DELIVERY.md), [tick adjustments](TICK-NSLEEP.md), [clock offsets](CLOCK-OFFSET.md), [Windows history](WINDOWS-NTP.md) and [one-shot timer controls](ONE-SHOT.md).
