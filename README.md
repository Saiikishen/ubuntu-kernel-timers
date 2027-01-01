# TimerLab · Ubuntu kernel timer diagnostics for QEMU/KVM

**TimerLab checks whether a timer that appears late inside a Linux VM also ran late on the host.** It boots Ubuntu under QEMU/KVM, runs Linux timer selftests and compares guest delays with host clock readings. When KVM traces are available, it reconstructs timer deadlines and checks how much a slowing host clock could explain.

TimerLab works with the packaged Ubuntu kernel alone. The separate [ubuntu-kernel-build](https://github.com/Saiikishen/ubuntu-kernel-build) project produces the small QEMU kernel used for comparisons.

## What the new probes verified

**Two experiments showed about 60 ms of extra delay. Only one established a regression.** In 26 QEMU/KVM boots on one WSL2 host, TimerLab checked 288 one-shot waits and 120 sleep groups. Four markers bracketed each one-shot measurement. Every guest delay fell inside the host's raw clock bounds.

| Baseline → candidate | Misses per 36 waits | Median paired change | Pairs eligible to vote | Verdict |
| --- | ---: | ---: | ---: | --- |
| [Stock Ubuntu → original minimal kernel](results/clock-review/original/regression/report.md) | 1 → 31 | +59.911 ms | 1/36 | Inconclusive |
| [Control → 60 ms expiry patch](results/clock-review/delay/regression/report.md) | 0 → 36 | +60.002 ms | 18/36 | Regression |
| [Control → full tickless support](results/clock-review/full/regression/report.md) | 0 → 0 | +0.079 ms | 33/36 | No regression detected |
| [Control → power management](results/clock-review/pm/regression/report.md) | 0 → 0 | −0.229 ms | 32/36 | Inconclusive |

**Why the original comparison remains open.** During the slow run, `adjtimex -p` showed a 9,167 µs tick in 122 of 177 samples. At the measured rate of 916.667 adjusted milliseconds per raw second, a full one-second countdown would take about 90.9 ms extra. The minimal kernel's median excess was 90.137 ms. Stock recorded a median of 644 local timer interrupts per boot versus 152 on minimal. More interrupts could shorten the final countdown, but totals cannot prove that a timer was rearmed. The configuration checks ran after the host rate settled. Neither isolated a cause.

**How the detector was tested.** A [guest-only kernel patch](https://github.com/Saiikishen/ubuntu-kernel-build/blob/dbea6aaa3394ba24eb9d7804d199e42c6b51179c/experiments/oneshot-delay.patch) moved one-shot expiry by 60 ms for the probe process. The two images used identical kernel configurations. Seven of twelve clock and mode combinations showed a repeatable slowdown. Five lacked enough eligible pairs. A [separate sleep comparison](results/clock-review/sleep/report.md) with port access enabled passed all 60 groups on each kernel.

**What Windows saw.** In an earlier periodic HPET test, the guest measured 0.557 ms of excess delay. The host observed the handler's memory write 454.766–455.451 ms late, and Windows received the marker 455.324 ms late. The new Windows observer started after the latest slow interval. Independent bare-metal Linux testing remains open.

[Study, raw captures and Windows evidence](results/clock-review/README.md) · [Rebuild the four guest images](https://github.com/Saiikishen/ubuntu-kernel-build/blob/dbea6aaa3394ba24eb9d7804d199e42c6b51179c/experiments/README.md) · [Decision rules](USAGE.md#check-for-kernel-regressions)

### Replay the new findings

From this checkout, with Python 3.10 or newer, run the following without a VM. The first command rebuilds the [clock audit](results/clock-review/audit.json). The next two print the inconclusive and regression findings respectively.

```sh
python -B experiments/clock-review/audit.py
python -B timerlab.py regress results/clock-review/original
python -B timerlab.py regress results/clock-review/delay
```

The new evidence and decision rules are in the source checkout. The downloadable prerelease below predates them.

## Install on Ubuntu

The [TimerLab Debian prerelease](https://github.com/Saiikishen/ubuntu-kernel-timers/releases/tag/v1.1.0-dev.0) installs `/usr/bin/timerlab` and the recorded traces. You can replay the experiments from any directory with Python 3.10 or newer. APT checks the Python dependency. QEMU and KVM are optional for replay and required for live capture.

Download the [36.4 MB package](https://github.com/Saiikishen/ubuntu-kernel-timers/releases/download/v1.1.0-dev.0/timerlab_1.1.0.dev0-1_all.deb) and its [SHA-256 checksum](https://github.com/Saiikishen/ubuntu-kernel-timers/releases/download/v1.1.0-dev.0/timerlab_1.1.0.dev0-1_all.deb.sha256) into the same folder. Run these commands there on Ubuntu.

```bash
deb=./timerlab_1.1.0.dev0-1_all.deb
sha256sum -c "$deb.sha256" &&
    sudo apt-get install --no-install-recommends "$deb"
timerlab --version
timerlab doctor --offline
timerlab replay --full --fail-on-regression
```

Expect `TimerLab 1.1.0.dev0`. The published prerelease reports `NO_REGRESSION` because the same two programs failed on both kernels. The current source also checks individual one-shot misses and returns `INCONCLUSIVE` on this replay. New reports go to `~/.local/state/timerlab/runs/` by default, or under `$XDG_STATE_HOME/timerlab/runs/` when configured.

[Build, verify or remove the package](PACKAGING.md) · [Run from a source checkout](#try-timerlab) · [Latest stable release](https://github.com/Saiikishen/ubuntu-kernel-timers/releases/latest)

### Installation test results

We installed and reinstalled the package with APT on **Ubuntu 24.04.4 LTS under WSL2**. A clean build of the tagged source passed **93 tests** and produced the same SHA-256 as the tested installer.

| Check | Result |
| --- | --- |
| Dependency resolution | APT selected Python in a simulated empty installation and left QEMU optional. On the existing machine, only TimerLab needed installation. |
| Offline replay outside the checkout | Rebuilt 190 timer observations, 168 one-shot cases and the earlier 384-wait stress study. All nine paired program outcomes were unchanged. |
| Live QEMU/KVM check | Four guest boots covered stock and custom kernels at idle and under CPU load. All 48 waits stayed below 40 ms of excess delay. Host timestamps confirmed all 48 verdicts. |
| Reinstallation | `dpkg --verify timerlab` passed. The installed command regenerated the live Markdown, JSON and HTML reports byte for byte. |

The live check used temporary KVM access for the test process. It exercised installation and capture on one WSL2 host. The [separate stress study](#how-did-load-change-timer-delays) below covers more workloads and repetitions.

[Installation evidence](results/packaging/README.md) · [Test log](results/packaging/installation-test.txt) · [Four-boot report](results/packaging/installed-smoke/report.md) · [Offline chart](results/packaging/installed-smoke/report.html)

## New in the v1.1 development version

- **Guest stress testing** measures one-shot timer delays during CPU work, memory sweeps and file I/O. Each round includes an idle control. An offline chart shows the median, 95th percentile and worst delay. [Run or replay the study](#test-timer-delays-under-load) · [Results](results/stress/README.md)
- **Automated regression detection** flags new failures across nine timer programs and checks for repeatable latency changes in paired kernel boots. [Run the detector](#check-for-a-kernel-regression) · [Decision rules and exit codes](USAGE.md#check-for-kernel-regressions)
- **Linux/KVM capture** runs on x86-64 Linux as an ordinary user with KVM access. Compare two kernels on one-shot timers, repeat a run or keep the guest tick active during idle. [Linux setup](LINUX.md)
- **One-shot replay** rebuilds 168 marked timer measurements and two separate control studies. The offline HTML explorer filters by run, clock, mode, idle tick setting and finding. [One-shot results](results/oneshot/report.md)
- **Failure analysis** checks whether the host clock slowed enough to explain a missed deadline. It reports inconclusive cases and flags sleep results where measurement overhead could change the verdict. [How the checks work](USAGE.md#how-timerlab-weighs-the-evidence)

## How did load change timer delays?

**Both kernels recorded lower median delays and higher 95th-percentile delays under every workload.** The largest increase was on the custom kernel during memory sweeps. Its 95th percentile rose from 0.806 ms at idle to 5.321 ms, about **6.6 times** the idle value. All 384 one-second waits stayed below the selftest's 40 ms limit for excess delay.

We ran four rounds on one WSL2 host boot, rotating the workload order across 32 QEMU/KVM guest boots. Each kernel and workload combination includes 48 waits. P95 is the third-largest delay in a sample of 48.

| Guest activity | Stock median | Stock P95 | Custom median | Custom P95 |
| --- | ---: | ---: | ---: | ---: |
| Idle | 0.376 ms | 0.839 ms | 0.353 ms | 0.806 ms |
| CPU | 0.168 ms | 2.426 ms | 0.134 ms | 3.596 ms |
| Memory | 0.284 ms | 2.273 ms | 0.190 ms | 5.321 ms |
| File I/O | 0.172 ms | 2.046 ms | 0.110 ms | 3.749 ms |

All three workloads kept both vCPUs busy. The memory workers swept 192 MiB in total per pass. File I/O used 4 KiB reads and writes on guest tmpfs. Physical disk latency remains untested.

The archived outer markers support all 384 passes. Of 288 comparisons with idle, 286 passed the host clock rate check. None had the inner timestamps needed to confirm a change in either direction. The percentiles describe the guests on this particular host boot.

[Study design and limits](STRESS.md) · [Full results](results/stress/report.md) · [Offline chart](results/stress/report.html) · [Raw evidence](results/stress/) · [JSON data](results/stress/report.json)

## Did the custom kernel regress?

**The custom kernel missed five deadlines with default guest ticks. All five coincided with a slowing WSL2 clock.** The two kernels met every deadline with periodic guest ticks enabled. These measurements leave the kernel's contribution unresolved.

We booted stock Ubuntu `6.8.0-155-generic` and the custom `6.8.12-timerlab` kernel side by side in QEMU/KVM. Three paired rounds per setting produced **12 guest boots and 144 one-shot measurements**. Each wait requested one second. The selftest counts a delay of 40 ms or more as a miss.

| Guest tick policy | Stock misses | Custom misses | Stock median delay | Custom median delay | Eligible pairs |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Default](results/regression/default/regression/report.md) | 0/36 | 5/36 | 0.799 ms | 11.957 ms | 0/36 |
| [Periodic, `nohz=off`](results/regression/periodic/regression/report.md) | 0/36 | 0/36 | 0.223 ms | 0.155 ms | 0/36 |

**Both archived comparisons are inconclusive.** Outer markers support 139 passes. The five misses coincided with host rates of 916–959 ms per raw second. These captures lack inner markers for confirming misses or computing bounded changes. The two batches also ran on different WSL2 boots.

Both kernels passed seven programs and failed `nsleep-lat` and `set-timer-lat`. Inside `set-timer-lat`, **11 additional one-shot waits** crossed the limit on the custom kernel. The [revised nine-program check](results/regression/suite/report.md) now returns `INCONCLUSIVE` even though the program-level verdicts were unchanged.

[Study methods, raw measurements and offline replay](results/regression/README.md)

## Did the same delays return on a different Linux host kernel?

The custom guest missed **9 of 12** one-shot deadlines directly under WSL2 and **0 of 12** when Ubuntu's generic kernel hosted KVM. Its median delay fell from **79.734 ms to 3.081 ms**. Stock Ubuntu missed three deadlines on the nested host, all on alarm clocks.

| Immediate KVM host | Stock failures | Custom failures | Stock median | Custom median |
| --- | ---: | ---: | ---: | ---: |
| [Earlier WSL2 pair 07](results/oneshot/07) | 1/12 | 12/12 | 27.636 ms | 90.005 ms |
| [WSL2 control for the host comparison](results/linux-kvm/wsl-control/report.md) | 0/12 | 9/12 | 24.032 ms | 79.734 ms |
| [Ubuntu 6.8.0-155-generic inside WSL2](results/linux-kvm/paired-ubuntu/report.md) | 3/12 | 0/12 | 13.750 ms | 3.081 ms |

Each column compares the same guest kernel across hosts. The guest image, test binary, QEMU and recorded VM settings matched. During all nine custom failures in the fresh WSL2 run, the host's adjusted clock advanced only 917–951 ms per raw second. The nested Ubuntu host advanced about 1,000 ms per raw second. This supports a host clock explanation for the custom guest's repeated misses.

**WSL2 remained underneath both environments.** These were single pairs on one computer. None of the 12 matching waits overlapped in the nested run, and two guest passes crossed the limit on the wider host marker interval. Independent Linux hardware remains untested. These runs cannot establish a kernel performance ranking.

**A borderline sleep result is inconclusive.** In the [stock sleep control](results/linux-kvm/ubuntu-sleep/report.md), one of 59 groups averaged 40.197 ms late. The time around both marker operations averaged 6.069 ms per call, enough to bring the estimate down to 34.128 ms. The actual QEMU log writes account for only 0.132 ms. VM exits and scheduling may contribute to the rest. A run without instrumentation is needed to quantify the effect.

[Study methods, raw captures and verification](results/linux-kvm/README.md) · [Interactive comparison](results/linux-kvm/index.html) · [All one-shot cases](results/oneshot/report.html)

Open the HTML files locally from a checkout to use the interactive views. The comparison switches between guest delays and the lower and upper bounds from host timestamps.

## Try TimerLab

With the [Ubuntu package](#install-on-ubuntu), replace `python timerlab.py` with `timerlab` in the examples below. Commands that read files relative to the repository still require a checkout or the corresponding installed input path.

From the checkout, with Python 3.10 or newer, run

```sh
python timerlab.py
```

This offline replay uses only the Python standard library. On systems with a `python3` command, use `python3 timerlab.py`. It rebuilds two complete guest traces and a separate clock study, compares the stock and custom kernel runs, and prints a new `runs/<id>/report.md` alongside `report.json`. No VM, administrator privileges or network connection are needed.

**Expected result** — The recorded kernel test shows `FAIL`. Seven of 19 one-second groups exceeded 40 ms of mean delay. The reconstruction reproduced 19 of 19 verdicts, with a maximum difference of 0.546 ms. A completed diagnosis exits successfully. Use `--fail-on-test` to treat a failing traced test as an error in automation.

### Test timer delays under load

Rebuild the stress report and interactive chart from the recorded guest boots offline.

```sh
python timerlab.py analyze results/stress
```

Open `report.html` in the printed output directory. Expand a workload to see the change from idle for each matching kernel, round, clock and timer mode.

For a fresh study, [prepare the stress guest](STRESS.md#run-a-new-study). On Linux/KVM, use `python3 timerlab.py stress --compare`. On Windows with Ubuntu in WSL2, check the setup and start the study from PowerShell.

```powershell
python timerlab.py stress --allow-wsl --distro Ubuntu --compare --check
python timerlab.py stress --allow-wsl --distro Ubuntu --compare
```

The four-round study took about 18 minutes on the test machine. Add `--profiles cpu --repeat 1` for a short CPU check with an idle control. Use `--fail-on-test` to return exit code 1 if any wait misses its deadline.

### Check for a kernel regression

Rebuild the program comparison and the two latency reports offline with Python 3.10 or newer.

```sh
python timerlab.py regress --fail-on-regression
python timerlab.py regress results/regression/default
python timerlab.py regress results/regression/periodic
```

Each command writes `report.md` and `report.json` to a new directory. For automation, `--fail-on-regression` returns **0** for no regression, **1** for a regression, **2** for invalid inputs or execution errors and **3** for inconclusive evidence. GitHub Actions runs the program check and tests the recorded latency findings on Ubuntu and Windows.

On a [prepared Linux/KVM host](LINUX.md) with both kernel images, run

```sh
python3 timerlab.py run --host linux --workload oneshot --compare --repeat 3 --fail-on-regression
```

Open `regression/report.md` in the printed run directory. The [decision rules](USAGE.md#check-for-kernel-regressions) explain which waits count and when the result is inconclusive.

### Run on Linux

The v1.1 development backend measures one-shot timers and sleeps on x86-64 Linux/KVM without Windows, root access or privileged tracing. After [preparing the guest images](LINUX.md), run

```bash
python3 timerlab.py doctor --host linux
python3 timerlab.py run --host linux
```

Use `--compare` to boot both kernels for one-shot timers. Add `--shots-only` to skip periodic test cases or `--nohz-off` to keep guest ticks running during idle. Use `--pair-nsleep` with port-capable kernels for a paired sleep test. [CPU affinity, preparation and limits](LINUX.md)

### Run on Windows with WSL2

For a new measurement on a prepared Windows + WSL2/KVM machine, use Windows Python from PowerShell.

```powershell
python timerlab.py run
```

This checks the lab, prepares the guest filesystem, boots the stock kernel and records the guest and host together. The WSL collectors use root privileges and temporary kernel probes. A non-root account prepares the guest and runs the VM. Capture observes the host clocks without setting them. A fresh checkout still needs the Linux lab inputs for live work.

**[Setup, commands and interpretation](USAGE.md)** · [Full nine-program comparison](results/v1-comparison/README.md) · [One-shot timer study](ONE-SHOT.md) · [Traced sleep test](results/v1-live/report.md) · [Investigation index](#what-the-experiments-show)

## Why the custom kernel missed more one-shot deadlines under WSL2

**[Follow individual LAPIC timer writes](results/lapic-rearm/README.md)** · [Offline timeline viewer](results/lapic-rearm/index.html)

During the earlier severe slowdown, stock first programmed a deadline near its final target about 664 ms into the one-second wait at the median. Custom did so after just 14 ms. The longer final countdown exposed custom to more clock stretch. Rewriting a near-identical deadline sometimes reduced stock's projected delay, but no such rewrite changed a projected miss into a pass. Six fresh boots showed the same ordering under a milder slowdown and both guests passed all 36 waits each. The two studies used separate custom builds with matching recorded configurations.

Both kernels passed seven of nine programs in the [v1.0.0 comparison](results/v1-comparison/README.md). Inside `set-timer-lat`, the stock kernel missed the 40 ms limit on **1 of 12** one-shot timers and the custom kernel missed it on **12 of 12**. We repeated that program with both guests running side by side on the same WSL host. Every one-shot timer fired exactly once. The failures were late deliveries.

| Guest setting | Paired runs | Stock failures | Custom failures |
| --- | ---: | ---: | ---: |
| Default idle behaviour | 5 | 1/60 | 59/60 |
| Periodic tick during idle (`nohz=off`) | 2 | 0/24 | 0/24 |

**These original one-shot captures used outer markers only.** They support 108 passes, leaving 60 misses unconfirmed externally. Median guest delays were **29.08 ms on stock** and **89.89 ms on custom** with default idle ticks. The [new four-marker study](results/clock-review/README.md) confirmed a similar gap on a later WSL boot.

![One-shot delays by kernel and idle setting, with the final KVM countdown plotted against observed delay](results/oneshot/oneshot.png)

WSL's adjusted clock often advanced just 917 ms per second on the raw clock. In four traced pairs, the median final countdown was 986 ms on custom and 317 ms on stock. Extra interrupts could have given the stock guest more chances to reset its countdown closer to the deadline. The timestamps do not establish which setting caused that behaviour.

Even printing test output mattered. [Controls with the original binary](ONE-SHOT.md#controls-using-the-original-binary) suggest that serial power management sometimes woke the stock guest early enough to shorten the countdown. Keeping periodic ticks on reduced the worst one-shot delay to 0.308 ms, at the cost of many more interrupts. These results show a host and guest interaction on one machine. They leave open which build settings contributed and what happened in the original boots without host traces.

[Full study and reproduction steps](ONE-SHOT.md) · [Boot summaries](results/oneshot/boots.tsv) · [Individual timers](results/oneshot/cases.tsv) · [Serial controls](results/oneshot/native/native-boots.tsv)

### Explore individual timers offline

The v1.1 development version can rebuild this study from the recorded captures. From the checkout, run

```sh
python timerlab.py oneshot
```

Choose **Inconclusive** in the HTML report to inspect the 60 late cases. Thirteen lacked a unique KVM timer candidate. For the remaining 47, subtracting estimated clock stretch yielded a negative residual in 23 cases. A negative residual makes that model unreliable for attribution. The historical evidence cannot establish the cause of any individual miss.

The command also writes Markdown, JSON and regenerated tables to a new directory. `python timerlab.py replay --full` includes the same study alongside the sleep diagnosis. [How to read the evidence and exit codes](USAGE.md#inspect-one-shot-timers)

## What the experiments show

This personal project boots two x86-64 Linux kernels with the same Ubuntu 24.04.5 Base filesystem and runs the default Linux `timers` selftests in each guest. The baseline is Ubuntu's packaged `6.8.0-155-generic` kernel. The second kernel is a local build of Ubuntu source package `6.8.0-155.155` with a small QEMU-specific configuration and a `-timerlab` release suffix.

The experiment asks whether the two configurations give the same functional results for the nine timer test programs. Both guests boot directly into the test runner with a fresh in-memory filesystem. The serial transcript records the guest's Ubuntu release, running kernel, and test output.

A follow-up investigation reran the two failing programs across 12 controlled boots. Both failed in all six default KVM boots and passed in all six TCG boots on this WSL machine. Keeping KVM enabled and selecting the HPET guest clocksource then produced a pass on both programs in one additional boot of each kernel. The project pairs guest test output with per-vCPU scheduling measurements and checks which clocksource the guest actually selected. [Investigation and reproduction steps](REPEATS.md) · [Measured results](results/repeats/report.md)

With `kvm-clock`, 11 of 15 periodic handlers missed the 40 ms limit on guest and host clocks. Each was already late at callback entry. With HPET, the guest saw zero late handlers, while host shared-memory measurements and Windows receipt times each identified 12 late signals. The last signal of HPET boot 3 was 0.557 ms late in the selftest, 454.766–455.451 ms late at the host-observed store and 455.324 ms late at Windows receipt. [Windows cross-check](results/clock-review/README.md#windows-cross-check) · [Trace methods](TRACING.md)

A host-side trace then followed the guest's timer count into WSL's KVM implementation. In one matched signal the guest requested 967.843 ms until its deadline. KVM's host timer fired after 1,055.852 ms of raw elapsed time, and the runnable vCPU waited 7 µs for a CPU. The WSL monotonic clock used by KVM was advancing at about 917 ms per external second during that measurement. [Virtual timer delivery and host scheduling](HOST-DELIVERY.md)

The WSL kernel recorded `chronyd` changing the clock tick from 10,000 to 9,167 µs while synchronizing to the Hyper-V clock. The revised nanosleep analysis supports clock stretch in four of seven failing groups. In a paired control under the same slow host clock, the default configuration failed all six supported clock cases, while periodic guest ticks passed all six with about 117 times as many local timer interrupts. [Tick writer, nanosleep results and reproduction](TICK-NSLEEP.md)

A five-minute clock trace found why WSL kept slowing down. Ubuntu's network time service repeatedly stepped WSL wall time forward toward `ntp.ubuntu.com`. Each observed step left WSL 2.65–2.69 seconds ahead of Hyper-V, and WSL's chrony service slowed the clock toward Hyper-V between steps. Windows UTC and direct Hyper-V reads agreed within the Windows measurement brackets. [Clock steps, original-boot evidence and reproduction](CLOCK-OFFSET.md)

Native Windows NTP measurements then found Windows about 2.68 seconds behind multiple public time services. The Windows Time event log and 19 WSL boot journals show when the discrepancy was first visible and what the morning synchronization and hibernation can explain. [Windows clock history and network measurements](WINDOWS-NTP.md)

## Recorded result

### Fresh checkout of v1.0.0

Both kernels completed all nine programs. Each passed seven and failed `nsleep-lat` and `set-timer-lat`. The difference in one-shot latency prompted the [paired experiments](ONE-SHOT.md). [Full results and verification](results/v1-comparison/README.md)

### Original comparison

On December 19, 2026, **both kernels passed seven programs and failed the same two**, `nsleep-lat` and `set-timer-lat`. Both guests selected `kvm-clock`. The packaged harness returned zero on each run even though two programs emitted `not ok`. The comparison reads those individual records. [Full comparison](results/comparison.md) · [Baseline TAP](results/baseline/timers.tap) · [Custom TAP](results/custom/timers.tap)

For example, `nsleep-lat` reported an average excess of **56.2 ms** on a relative `CLOCK_REALTIME` sleep with the stock kernel and **90.1 ms** with the custom kernel. Both exceeded the test's 40 ms bound. These are individual observations from one boot per kernel under nested virtualization. The shared failures and different latency measurements warrant repeat runs before drawing a conclusion about kernel performance.

### Kernel configurations

| Setting | Ubuntu generic | Local build |
|---|---|---|
| Kernel release | `6.8.0-155-generic` | `6.8.12-timerlab` |
| Configured timer tick (`CONFIG_HZ`) | 1,000 Hz | 250 Hz |
| Configured preemption | Voluntary, with dynamic preemption enabled | No forced preemption (`PREEMPT_NONE`) |
| Power management (`CONFIG_PM`) | Enabled | Disabled |
| High-resolution timers and POSIX timers | Enabled | Enabled |

Both kernels come from the same Ubuntu source package version. The packaged kernel uses Ubuntu's ABI release naming. The local build uses the version in the source Makefile and the lab's suffix. Several configuration options change together, so this comparison cannot attribute a timing difference to the tick rate alone.

## Reproduce the experiment

Run the commands in Ubuntu WSL from this project directory. On the original machine, open PowerShell here and enter `wsl -d Ubuntu`. The host needs an amd64 Ubuntu build environment with GCC, GNU make, binutils, flex, bison, bc, rsync, Python 3, OpenSSL development headers, and the usual shell utilities. The preparation script downloads the kernel packages, libelf headers, and cpio locally. Large files are kept under `~/ubuntu-kernel-timers-lab`. Use `LAB_DIR` to choose a different Linux filesystem. The original QEMU build is at `~/qemu-dev/build/qemu-system-x86_64`. Set `QEMU_BIN` to use another build that supports the `pc-i440fx-10.0` machine.

```bash
bash scripts/prepare.sh
bash scripts/pack-guest.sh
```

These steps extract the packaged Ubuntu kernel, compile the timers programs from the matching source, and pack one guest image. Assemble it once for the entire comparison. The published Ubuntu Base image checksum is pinned in the packaging script.

Run the baseline. On this WSL installation, the normal account needs temporary membership of the `kvm` group for the QEMU process. This command grants that access just for the run.

```bash
run_dir="results/run-$(date -u +%Y%m%dT%H%M%SZ)"
sudo -u "$(id -un)" -g kvm -- env HOME="$HOME" ACCEL=kvm \
    bash scripts/boot.sh baseline "$run_dir/baseline"
```

### Compare a second kernel

Use an existing compatible x86-64 `bzImage` or follow the [standalone builder instructions](https://github.com/Saiikishen/ubuntu-kernel-build#readme). The example below points to the builder's output. Change only the kernel image and keep the guest filesystem and QEMU settings fixed.

```bash
image="$HOME/ubuntu-kernel-build-output/bzImage"
sudo -u "$(id -un)" -g kvm -- env HOME="$HOME" ACCEL=kvm CUSTOM_KERNEL="$image" \
    bash scripts/boot.sh custom "$run_dir/custom"
python3 scripts/compare.py "$run_dir/baseline" "$run_dir/custom" \
    > "$run_dir/comparison.md"
cat "$run_dir/comparison.md"
```

If your account already has read/write access to `/dev/kvm`, omit the `sudo` prefix and keep the environment assignments. If KVM is unavailable, set `ACCEL=tcg` for **both** runs and omit sudo. Software emulation changes timer behavior. Each invocation needs a new result directory so previous captures survive reruns.

For an automated comparison from PowerShell, pass the absolute WSL image path to `python timerlab.py run --compare --custom-kernel /path/to/bzImage`. See [image selection and defaults](USAGE.md#select-a-comparison-kernel).

## Read the evidence

- `timers.tap` contains the test protocol and each program's diagnostics. Start here if a test fails.
- `kernel-release.txt`, `kernel.config`, and `clocksource.txt` describe the running guest. The stock config comes from the Ubuntu package. The custom kernel exposes its config through `/proc/config.gz`.
- `test-files.sha256` identifies the installed test suite. `host-manifest.txt` records the QEMU binary, guest filesystem and kernel image hashes alongside the machine settings.
- `scripts/compare.py` checks that both guests ran the same binaries with the same emulator, guest filesystem and settings. It requires a complete test plan from each guest and reports the outcome of each top-level program. Read those outcomes even when the harness exit code is zero.

The default test list comes from the pinned kernel source. Some other binaries installed alongside it exercise clock changes and are excluded by the upstream default list. The VM has no network interface or persistent disk. Timing assertions can be sensitive to WSL and host scheduling. Treat a changed outcome as a finding to investigate by repeating the run under comparable load.

To trace a sleep-latency result yourself, open `~/ubuntu-kernel-timers-lab/src/tools/testing/selftests/timers/nsleep-lat.c` and look for `nanosleep_lat_test`. It takes ten samples and compares the average excess sleep time with a 40 ms bound. The corresponding `Large rel latency` or `Large abs latency` line in `timers.tap` gives the excess in nanoseconds. Divide by 1,000,000 to read milliseconds. Some clock IDs are skipped inside a program even when the program as a whole passes.

## References

- [Linux kernel selftests](https://docs.kernel.org/dev-tools/kselftest.html)
- [Ubuntu Base images and checksums](https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/)
- [Separate Ubuntu kernel builder for QEMU](https://github.com/Saiikishen/ubuntu-kernel-build)
