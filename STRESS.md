# TimerLab under load

The `stress` command measures a one-second Linux timer while the guest is idle or running two background workers. It pairs each loaded wait with an idle wait from the same kernel, round, clock and timer mode. Guest images run on QEMU/KVM with two vCPUs, 1 GiB of RAM, no persistent disk and no network.

[Recorded measurements](results/stress/report.md) · [Interactive comparison](results/stress/report.html) · [All marker bounds and worker counters](results/stress/report.json)

## What the archived study shows

On one WSL2 host, both kernels passed all 384 waits across 32 boots. The host clock ran close to 1,000 adjusted milliseconds per RAW second. In this study even the idle custom kernel passed all 48 waits. The [earlier one-shot study](ONE-SHOT.md) recorded a much slower host clock during many of its misses. These studies cannot isolate a kernel or workload effect across different host conditions.

Each loaded profile had a lower guest median and a higher guest P95 than its idle control. For example, the custom kernel's P95 rose from 0.806 ms at idle to 5.321 ms under memory load. The original probe supplied host upper bounds that support all 384 passes. Only 286 of 288 load-to-idle matches met the rate checks, and none had inner markers. Consequently **zero pairs qualify for a two-sided host comparison**. The guest differences remain visible in the report.

## Rebuild the results offline

From the TimerLab checkout, run

```sh
python timerlab.py analyze results/stress --output runs/stress-replay
python timerlab.py report runs/stress-replay --json
```

Choose a new output path each time or omit `--output`. Open the resulting `report.html` locally to switch between the median, 95th percentile and worst delay. Expand a workload to see the guest delays and host bounds for each pair. Reanalysis uses the raw measurements and validates the guest identities, markers and worker records. It runs without a VM or network connection.

## Run a new study

Use the [Linux host preparation steps](LINUX.md#prepare-a-host). The full setup builds `guest-stress.cpio.gz` along with the other guest images. Rebuild this image before a live run if it predates the two additional markers. On a prepared lab with QEMU, the timestamp shim and the pinned source already available, run the following from the Linux shell.

```bash
lab=${LAB_DIR:-"$HOME/ubuntu-kernel-timers-lab"}
TRACE_GUEST=stress GUEST_IMAGE="$lab/trace/guest-stress.cpio.gz" bash scripts/pack-guest.sh
```

From Linux with KVM access, check prerequisites and start the paired study.

```sh
python3 timerlab.py stress --compare --check
python3 timerlab.py stress --compare --repeat 4
```

From Windows PowerShell on a prepared WSL2 machine, use Windows Python in the same checkout.

```powershell
python timerlab.py stress --allow-wsl --distro Ubuntu --compare --check
python timerlab.py stress --allow-wsl --distro Ubuntu --compare --repeat 4
```

The Windows launcher uses WSL's `runuser` to start the Linux command as the distribution login with temporary KVM group access. The account's permanent groups stay unchanged. Running the Linux command directly inside WSL requires KVM access and `--allow-wsl`. Both routes label the host as WSL.

| Option | Effect |
| --- | --- |
| `--profiles cpu memory io` | Default set. Specify one or more profiles, for example `--profiles io`. The idle control always runs. |
| `--compare` | Run stock and custom guests together in each batch. Omitting this measures only the packaged kernel. |
| `--custom-kernel /path/to/bzImage` | Select an existing second kernel with `--compare`. Use an absolute Linux path. |
| `--repeat 4` | Four rounds by default. Each includes one idle batch and one batch per requested workload. |
| `--nohz-off` | Keep the scheduler tick running during guest idle. The older alias `--periodic` has the same effect. Stress runs only one-shot timer cases. |
| `--check` | Check the lab, kernel images, QEMU and KVM without starting guests. |
| `--fail-on-test` | Exit 1 if any one-shot delay reaches 40 ms. A completed report otherwise exits 0. Incomplete or inconsistent evidence returns 2. |

Live output must be a new directory inside the checkout. `--lab-dir`, `--qemu-bin` and `--machine` select the same inputs as the [Linux backend](LINUX.md). For a short check, try `--profiles cpu --repeat 1`. Each batch takes just over a minute on the recorded machine. Four full rounds take about 18 minutes.

## What each workload does

| Profile | Guest activity | Recorded work |
| --- | --- | --- |
| Idle | No background workers | Timer and interrupt records only |
| CPU | Two threads continuously update integer checksums | Arithmetic iterations |
| Memory | Each thread updates one word on every 64-byte cache line in a private 96 MiB region | Address range swept, including repeated passes |
| File I/O | Each thread writes, reads back and verifies 4 KiB blocks in its own 8 MiB file on guest tmpfs | Bytes read plus bytes written |

The [worker](trace/stress-worker.c) completes one warm-up pass per thread before reporting readiness. The [guest launcher](trace/stress-guest.sh) then waits one second, runs the test, stops both threads and saves their counters. A 75-second worker timeout bounds each load. The tmpfs files are unlinked immediately after creation and disappear on close. This measures the kernel's in-memory file path. The custom kernel lacks block-device support, so these figures cannot describe SSD or disk performance.

The workloads also share CPU costs. The counters show how much CPU time they used. Two CPU seconds per elapsed second means two busy vCPUs. Memory counters describe repeated scans of 192 MiB in total. They do not measure physical bus bandwidth or memory exhaustion.

## Interpret the measurements

- The instrumented `set-timer-lat` probe selects the 12 one-shot cases only. Each of six clocks runs in absolute and relative mode. The test requests one second and observes each case for five seconds to verify that the timer fired exactly once.
- With all three loads, each four-round study places every profile once in each position and reverses the launch order of the two kernels between rounds. The archived guests ran concurrently without explicit CPU pinning. They could compete for host CPU time. Keep paired and single-guest results separate.
- **Delay** is elapsed time beyond the requested second. The median, nearest-rank P95 and worst value use every wait per kernel and profile. With 48 waits, P95 is the third largest. A small sample gives a coarse estimate of rare delays.
- **Matched change** is the median of individual loaded-minus-idle differences in guest delay. A negative value means the guest recorded a smaller delay under load. This statistic can differ from the difference between the two pooled medians. Idle and loaded waits ran in separate boots.
- **Eligible pairs** require [inner and outer markers](ONE-SHOT.md#how-the-new-probe-bounds-a-wait) on both waits. The host RAW bounds must corroborate each guest verdict at the 40 ms limit. Both host MONOTONIC rates must be within 5 ms per RAW second of 1,000 and one another. The main results retain every sample. The filtered median still describes guest measurements.
- **Host change** ranges from the loaded lower bound minus the idle upper bound to the loaded upper bound minus the idle lower bound. A range including zero leaves the direction uncertain. The JSON fields `raw_delta_low_ns` and `raw_delta_high_ns` are null if either wait lacks inner markers. Serial writes and scheduling can obscure small differences.
- **Local interrupts** count guest local timer interrupts across both vCPUs over the complete test. A busy guest can stay out of tickless idle. Interrupt counts alone cannot tell which timer callback or scheduling decision caused a delay.

This comparison studies the effect of workloads within each kernel. For the separate check for a change between kernels, use [regression detection](USAGE.md#check-for-kernel-regressions).
