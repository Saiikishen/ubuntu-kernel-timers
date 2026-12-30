# TimerLab on a Linux KVM host

The Linux backend runs two instrumented Ubuntu timer selftests. It checks each guest measurement against timestamps taken by QEMU on the Linux host. It also measures how quickly the host's adjusted monotonic clock advances against its raw clock. The [stress command](STRESS.md) runs the one-shot cases at idle and under guest CPU, memory and file I/O load.

## Prepare a host

The four-marker probe, `--pair-nsleep`, `--shots-only`, `--pin-cpus` and `--nohz-off` require the revised source checkout and freshly prepared probes. The published dev.0 installer predates these changes. For options supported by your [Debian package](PACKAGING.md), substitute `timerlab` for
`python3 timerlab.py` and use `bash /usr/share/timerlab/scripts/prepare-linux.sh`
when preparation is needed. Installed commands support output directories
outside the checkout. The relative output paths below resolve from your current directory.

Use an x86-64 Linux host with hardware virtualization, an accessible `/dev/kvm`, Python 3.10 or newer, Bash, GNU coreutils, and a dynamically linked QEMU system emulator with KVM, i440fx and the Nehalem-v1 CPU model. Run as an ordinary user with KVM access. There is no software emulation fallback. The VM uses two vCPUs and 1 GiB of memory per kernel, no network and no persistent guest disk.

The capture code uses prepared files. The included build script targets amd64 Ubuntu with the [build prerequisites](README.md#reproduce-the-experiment) plus curl, gzip, tar and a working compiler. It downloads the pinned packages and Ubuntu Base archive when missing. Older packages must still be available from the configured repositories or in the lab cache. In the checkout on Linux, run

```bash
bash scripts/prepare-linux.sh
python3 timerlab.py doctor --host linux
python3 timerlab.py run --host linux
```

Preparation reuses a prepared source tree and refreshes the one-shot, sleep and stress guest images and the QEMU timestamp shim under `$LAB_DIR/trace`. Skip it when the needed files are already prepared and you want identical binary inputs. The default lab is `~/ubuntu-kernel-timers-lab`. Both live commands accept `--lab-dir` and `--qemu-bin`, or use `LAB_DIR` and `QEMU_BIN`. The backend looks for the local QEMU build and then for a system installation. It prefers `pc-i440fx-10.0` and uses QEMU's `pc` alias if necessary. Supply `--machine pc-i440fx-10.0` to require the original machine.

## Compare two kernels

With the separate [kernel builder](https://github.com/Saiikishen/ubuntu-kernel-build) or another compatible x86-64 image, select the same files in both runs. The commands below use three paired one-shot runs and three stock sleep runs per setting. Each workload takes several minutes per round.

```bash
kernel="$HOME/ubuntu-kernel-build-output/bzImage"
python3 timerlab.py doctor --host linux --compare --custom-kernel "$kernel"
python3 timerlab.py run --host linux --compare --custom-kernel "$kernel" --repeat 3 --output runs/linux-default
python3 timerlab.py run --host linux --compare --custom-kernel "$kernel" --repeat 3 --periodic --output runs/linux-periodic
```

- Use a fresh output path inside the checkout. Omit `--output` to create a unique directory. Use `--workload oneshot` or `--workload nsleep` to select one test. The default runs both sequentially.
- With `--compare`, the two one-shot guests start together. The launch order reverses on alternate rounds. Without `--compare`, only the packaged kernel runs. A second VM adds CPU load.
- Sleep measurements use the baseline guest alone by default. Use `--workload nsleep --compare --pair-nsleep` to compare kernels with `CONFIG_X86_IOPL_IOPERM=y`. The [original custom build](results/custom/kernel.config) lacks it. Rebuild with `PORT_IO=1` in the standalone builder. One-shot markers use COM2.
- `--nohz-off` (older alias `--periodic`) sets the guest's `nohz=off` to keep ticks running during idle. The default one-shot workload also executes the periodic set-timer-lat cases but scores only one-shots. Use `--workload oneshot --shots-only` to skip those periodic cases.
- Optional `--pin-cpus 2,4:8,10` restricts the two QEMU processes to disjoint sets of available Linux CPUs via taskset. Choose at least two logical CPUs per guest from your host's allowed list. The assignment reverses on alternate rounds. A single guest takes one mask such as `--pin-cpus 2,4`. This does not reserve CPUs, assign individual vCPU threads or control Windows scheduling. Without this flag, QEMU inherits the launcher's affinity. [Recorded masks and outcomes](results/clock-review/README.md)
- `--fail-on-test` returns 1 if any included one-shot or sleep group fails. Normal completion returns 0 even when measured delays fail. An incomplete capture, bad manifest or failed launcher returns 2. Diagnostics stay in the run directory.
- Linux is the default live backend when invoked from Linux. Windows Python retains the Windows/WSL tracer. Running the Linux backend inside WSL requires explicit `--allow-wsl` and produces a labeled WSL control. Adding that flag never relabels a detected WSL host.

## Read and verify the results

```bash
python3 timerlab.py report runs/linux-default
python3 timerlab.py report runs/linux-default --json
python3 timerlab.py analyze runs/linux-default --output runs/linux-recheck
```

The run directory contains the capture plan in `linux-host.json` and one directory per boot. The launcher records the host and guest boot IDs, VM settings, kernel and guest image hashes, QEMU and shim hashes, guest probe digest, serial log, selftest output and clock samples. Reanalysis rebuilds the reports from copies of these inputs. For independently recorded captures, preserve the whole directory, including `capture-complete.txt`.

| Measurement | Linux guest | Host observation | Failure criterion |
| --- | --- | --- | --- |
| One-shot | Full `set-timer-lat` with COM2 markers, host CPU model | QEMU timestamps 12 one-second cases | Excess of at least 40 ms |
| Sleep | `nsleep-lat` with port 0xe9 markers, Nehalem-v1 CPU | QEMU timestamps each sleep, including warmups | Mean excess above 40 ms over ten sleeps |

The one-shot verdict excludes the test program's periodic timers. The sleep verdict includes all measured durations. A failing clock may stop before reaching every duration. The JSON report retains clock, mode, bounds and guest delay for each measurement. Failed sleep groups also carry the ten individual excess times in `call_excess_ns`. Relative groups include time between calls in the original mean. Inspect `nsleep-clock-samples.tsv` for marker costs and individual sleep intervals.

In the table, the rate is the median adjusted milliseconds per raw second across one-second measurements. A rate near 1,000 means the clocks advanced together during those intervals. A value near 917 resembles the slow host clock seen in the WSL study.

For failed relative sleep groups, TimerLab compares the original loop mean with the inner mean and the time bracketed around both marker operations. It flags `marker_sensitive` if the inner mean passes and removing the bracket time would also make the loop pass. This preserves the guest failure and makes the measurement inconclusive. The brackets can include preemption and VM exits. A separate run with the original binary is needed to quantify the effect.

QEMU timestamps marker writes in `CLOCK_MONOTONIC_RAW`. For one-shots the sequence is S, start read, s, arm, signal, e, end read, E. The shorter s–e interval can confirm a miss. The longer S–E interval can confirm a pass. Earlier captures have only S–E. Sleep groups have different marker placement and one-sided bounds. A separate process samples `CLOCK_MONOTONIC`, RAW and read-only `adjtimex` state approximately every 10 ms. Host and guest clocks can share hardware. This backend leaves the host clock unchanged and runs without privileged KVM tracing. It cannot identify an individual KVM timer rearm or disambiguate all scheduling latency.

## What counts as reproduction

The report compares the same clock, mode and duration with [untraced WSL pair 07](results/oneshot/07) or [periodic pair 03](results/oneshot/03). Sleep results use the [stock sleep controls](results/tick-nsleep/controls). There is no matching archived custom sleep control. The comparison flags changed input hashes and VM settings. Check the hardware, workload concurrency, observed clock rates and sample counts before drawing conclusions.

A virtual Linux host can still be affected by its outer hypervisor. TimerLab records kernel, CPU and virtualization hints. Absence of those hints cannot certify bare metal. A nested Ubuntu VM running under WSL tests a different immediate KVM host kernel while retaining Windows and WSL in the timing path. Only a machine booted independently of WSL can resolve the remaining host comparison. Keep runs from different environments separate and review logs before sharing them.
