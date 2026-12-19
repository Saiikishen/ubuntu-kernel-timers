# Where did the timer delays show up?

The initial QEMU/KVM experiment reported failures in `nsleep-lat` (how late a sleeping thread wakes) and `set-timer-lat` (how late a timer signal arrives). This follow-up runs those two installed Linux selftest programs without changing their code or tolerances.

## Findings on this machine

The [follow-up trace](TRACING.md) adds an external clock and an observation inside the signal handler to distinguish late delivery from a change in the guest's measurement of elapsed time.

All six primary KVM boots failed both programs. All six TCG boots passed both. Keeping the kernel image fixed and changing the accelerator produced the same split for stock and custom. Switching between the 1,000 Hz stock configuration and the 250 Hz custom configuration within an accelerator preserved the program verdicts. The two kernel configurations differ in several other settings as well.

**Keeping KVM enabled and selecting HPET changed the outcome on both kernels.** The guests confirmed `hpet` at test startup. Both programs passed, and the selected periodic timer maximum was **0.84 ms on stock** and **0.83 ms on custom**. These were single follow-up boots. Across the tested configurations, the strongest lead is the guest timekeeping path with `kvm-clock` under nested KVM on this machine. Different clocksources also change how the test timestamps events. These measurements alone cannot separate late timer delivery from an error in elapsed-time measurement. [Clocksource controls and verified inputs](results/repeats/report.md#kvm-clocksource-controls)

| Execution mode | Stock median maximum, ms (range) | Custom median maximum, ms (range) |
|---|---:|---:|
| Nested KVM | 90.55 (85.83–90.59) | 85.39 (52.78–88.70) |
| TCG software emulation | 0.88 (0.59–1.13) | 0.72 (0.35–1.42) |

These figures are for the same relative periodic monotonic signal, with three independently booted measurements in each cell. Every KVM measurement exceeded the program's 40 ms bound. Host runnable-wait time was below 0.001% of sampled vCPU time in both test phases of every primary KVM boot. The observation does not identify which stage of virtual timer delivery produced an individual late signal. [Per-boot report](results/repeats/report.md) · [Per-clock data](results/repeats/clocks.tsv)

The direct WSL reference recorded **3.14 ms** for the matched monotonic signal. Both programs still failed overall. The nanosleep failures involved `CLOCK_REALTIME` and `CLOCK_TAI`, and the signal test reported a late absolute periodic TAI timer. Some clock-specific failures can therefore occur outside QEMU on this host. Looking at the individual monotonic scenario distinguishes the observed nested-KVM pattern from those other failures. [Direct WSL test output](results/repeats/wsl-reference/timers.tap)

Requesting TSC under KVM left `kvm-clock` selected at test startup on both kernels. In separate short KVM diagnostic boots, both kernels marked TSC unstable because the virtual CPUs' timestamp counters were unsynchronized. Eight successive samples on each kernel listed `kvm-clock`, `hpet`, and `acpi_pm` as available. This explains the unsuccessful TSC selection. The reason for the timer delays remains open. [Stock kernel messages](results/repeats/clocksource-probes/baseline/clocks.log) · [Custom kernel messages](results/repeats/clocksource-probes/custom/clocks.log)

![Paired timer measurements under KVM and TCG, with a 40 ms threshold](results/repeats/periodic-latency.png)

## Experiment

Each of three blocks boots both the packaged and custom Ubuntu kernel under both QEMU/KVM and QEMU's TCG software emulator. Only one guest runs at a time. The order of kernels and accelerators changes between blocks. All 12 boots use one QEMU executable, one Ubuntu Base image, the same two test binaries, the same named `Nehalem-v1` CPU model, two vCPUs, and 1 GiB of RAM. Selecting a common CPU model also means these KVM boots differ from the first experiment, which requested the host CPU.

The preselected quantitative comparison is the maximum signal lateness for `CLOCK_MONOTONIC RELTIME PERIODIC`. The test arms a one-second periodic timer and observes five signals. This yields one maximum per boot. The report compares these maxima within each block along with the overall program verdicts. A passing program can include skipped clock cases. A failing program can still pass this particular timer scenario.

One additional run executes the identical two binaries as a normal user on the WSL kernel, outside QEMU. It uses the same computer and omits the nested guest. Its kernel, privileges, CPU allocation, userspace and clocksource can differ. The ordinary monotonic clock is useful as a reference across environments. It does not require the wake-alarm privileges used by some other clock modes.

Follow-up boots keep KVM and request a particular guest clocksource, once per kernel per requested clock. TSC was requested first because it appeared in the TCG measurements. HPET was requested after confirming its availability. The report checks the clocksource from inside each guest, the kernel image and suite hashes, and the rest of the launch settings. A clocksource reads elapsed time. Clock events and interrupts that wake a task are separate parts of timer delivery.

## What the instrumentation adds

The upstream selftests provide correctness verdicts. `rtla timerlat` measures latency at interrupt and thread wakeup inside the monitored kernel. Here, a lightweight Python sampler also records each QEMU vCPU thread's Linux run-queue wait once per second on the WSL side. It uses serial test headings to assign intervals to the program that was running. Each trial keeps both the original TAP output and the scheduler samples. [Linux selftests](https://docs.kernel.org/dev-tools/kselftest.html) · [rtla timerlat](https://docs.kernel.org/tools/rtla/rtla-timerlat-top.html) · [Linux scheduler statistics](https://docs.kernel.org/scheduler/sched-stats.html)

Run-queue wait is time when a vCPU thread was runnable but waiting for WSL's Linux scheduler. Time when Windows or Hyper-V pauses WSL is outside that measure. The sampler resolves test phases rather than individual wakeups. Guest `/proc/stat` snapshots record the steal time the guest kernel exposes. A zero or unavailable counter can reflect the accounting available in that environment.

## Reproduce

Start in the project directory in Ubuntu WSL with the original kernels and installed timers suite prepared as described in the [project guide](README.md). Use a fresh results directory. The native WSL reference uses the normal user account. Only the VM launcher requires access to `/dev/kvm`.

```bash
lab=${LAB_DIR:-"$HOME/ubuntu-kernel-timers-lab"}
out="results/repeats-$(date -u +%Y%m%dT%H%M%SZ)"
GUEST_IMAGE="$lab/guest-focus.cpio.gz" bash scripts/pack-guest.sh
sudo -u "$(id -un)" -g kvm -- env HOME="$HOME" LAB_DIR="$lab" \
    bash scripts/run-repeats.sh "$out"
bash scripts/wsl-reference.sh "$out/wsl-reference"
for variant in custom baseline; do
    sudo -u "$(id -un)" -g kvm -- env HOME="$HOME" LAB_DIR="$lab" \
        FOCUS=1 CPU_MODEL=Nehalem-v1 ACCEL=kvm GUEST_CLOCKSOURCE=tsc \
        bash scripts/boot.sh "$variant" "$out/kvm-tsc/$variant"
done
for variant in baseline custom; do
    sudo -u "$(id -un)" -g kvm -- env HOME="$HOME" LAB_DIR="$lab" \
        FOCUS=1 CPU_MODEL=Nehalem-v1 ACCEL=kvm GUEST_CLOCKSOURCE=hpet \
        bash scripts/boot.sh "$variant" "$out/kvm-hpet/$variant"
done
python3 -B scripts/analyze-repeats.py "$out" --clocks-tsv "$out/clocks.tsv" > "$out/report.md"
# Optional figure, using Python with Matplotlib installed
python3 -B scripts/plot-repeats.py "$out/clocks.tsv" "$out/periodic-latency.png"
```

The sequence file records each completed boot's start and finish time. Rerunning the same sequence resumes after completed boots. Each trial directory retains the full serial log, per-clock test output, guest configuration, boot identity, input hashes, and host scheduling samples.

### Capture notes

The first attempt at block 3, KVM/custom, reset before its complete results archive reached the host. The partial serial log recorded both failures and a selected timer maximum of 86.25 ms. The replacement used the identical image, yielded 85.39 ms, and supplied a complete archive. Only the replacement contributes to the three-boot summary. The archived attempt is available for inspection. [Partial serial transcript](results/repeats/incomplete-kvm-rep3-custom/serial.log)

An early direct-WSL capture also exposed a logging issue: the upstream runner writes nested test output through a separate file descriptor. When stdout pointed directly at a regular file, parts of the nested TAP text were overwritten. The reference command now pipes output through one writer, as the guest runner does. The reported direct-WSL measurement comes from a fresh, complete capture.

Future guest builds drain the serial transmitter before reboot. Two separate diagnostic boots verified that a 128 KiB payload arrived byte-for-byte on each kernel and recorded clock availability at one-second intervals. The timer experiments all used the same frozen guest image. The transport verification runs are excluded from the timer statistics.
