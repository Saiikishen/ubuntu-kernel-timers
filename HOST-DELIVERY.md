# Why did the timer callback start late under kvm-clock?

The [guest tracing experiment](TRACING.md) showed that the application was already late when the Ubuntu kernel began processing its timer. This follow-up follows the same one-second periodic `set-timer-lat` case through the WSL kernel that runs QEMU's vCPUs.

The [next experiment](TICK-NSLEEP.md) traced the process changing WSL’s clock tick and tested the separate `nsleep-lat` failure against the same mechanism.

## Where the delay accumulated

**The guest asked for the right deadline. The countdown that KVM programmed on WSL's monotonic clock consumed more time on an independent clock.** By the time the virtual local APIC timer fired, nearly all the observed delay had already accumulated. WSL then woke the vCPU and injected the interrupt within tens of microseconds. [All signals and host clock cross-checks](results/host-delivery/report.md)

Three fresh boots traced the guest timer request as well as the host timer. In all **15 of 15** signals, the deadline submitted to the guest clock-event layer equaled the POSIX deadline, and the guest LAPIC count matched the count KVM received on that vCPU. For every signal, subtracting the guest-requested interval from the directly observed WSL RAW arm-to-fire interval reproduced the guest callback lateness to within **0.20 ms**. Both endpoints of the host interval are timestamped in the same clock, so this comparison does not require interpolation.

| Boot | Original selftest maximum | Host-confirmed classification at 40 ms | WSL monotonic ms per Windows second during the case |
|---|---:|---|---:|
| Programming boot 1 | 88.18 ms | 2 late, 3 within | 916.672 |
| Programming boot 2 | 23.31 ms | 5 within | 977.310 |
| Programming boot 3 | 90.84 ms | 2 late, 2 within, 1 unresolved | 916.671 |

The unresolved store in boot 3 was **39.752–40.390 ms** late on the host. The four clearly late signals took **5–7 µs** of runnable wait from the host scheduler wakeup until dispatch. A separate boot without the two guest programming probes reproduced four more late handlers in five signals, with the same long countdown and short vCPU dispatch. [Per-boot results](results/host-delivery/report.md) · [Guest-to-host timer joins for boot 3](results/host-delivery/programmed/rep3/delivery-wakes.tsv)

![Across 15 matched signals, excess time spent in the host timer closely follows guest callback lateness](results/host-delivery/timer-delay.png)

### One 88 ms miss from request to application

In programming boot 1, signal 3, the guest had **967.843 ms** left until the periodic deadline when it last programmed the local APIC. It wrote a count of **60,491,163**. KVM saw the same count.

| Stage | Observed duration |
|---|---:|
| Host LAPIC arm to firing, measured by WSL RAW | 1,055.852 ms |
| Excess over the guest request | 88.009 ms |
| Host timer-base timestamp past its own WSL MONOTONIC deadline | 3.593 µs |
| Host timer fired → vCPU runnable | 5 µs |
| Runnable → vCPU scheduled | 7 µs |
| vCPU scheduled → KVM injected timer interrupt (vector 236) | 25 µs |
| Guest timer interrupt entry → guest POSIX timer callback | 4 µs |
| Guest POSIX timer callback lateness | 88.101 ms |
| Application store lateness, independently bounded on host | 88.090–88.750 ms |

The 967.843 ms covers the last hardware-timer countdown before the signal. The original userspace timer remained periodic at one second. Linux may reprogram the per-CPU timer between arming the userspace timer and delivering the signal. [Per-signal timestamps and joins](results/host-delivery/programmed/rep1/delivery-wakes.tsv)

### Why the two clocks diverged

Windows QPC and WSL RAW agreed closely during each five-signal case. During the two programming boots with the largest misses, WSL MONOTONIC advanced about **916.7 ms per Windows second**. At that rate, a countdown of one WSL monotonic second takes about **1.091 external seconds**. The rate varied across measurement windows. [Clock-rate estimates and uncertainty](results/host-delivery/report.md#cross-check-against-windows)

A read-only `adjtimex` query provides a host-side explanation for that rate. In programming boot 3, all 46 samples during the five signals reported a **9,167 µs tick** at `USER_HZ=100` and a fine frequency correction of about **−33.6 ppm**. These values predict about 916.67 ms of adjusted time per raw second. Boot 1 recorded a 10,000 µs tick before the workload and 9,167 µs after it. The records establish the clock adjustment and its effect on these KVM timers. They leave open which component selected the adjustment. This experiment only read the settings. [Boot 3 clock samples](results/host-delivery/programmed/rep3/host-clock-pairs.tsv) · [Boot 1 adjustment snapshots](results/host-delivery/programmed/rep1/host-discipline.tsv) · [Linux clock discipline](https://github.com/microsoft/WSL2-Linux-Kernel/blob/linux-msft-wsl-6.6.87.2/kernel/time/ntp.c#L238-L264) · [Linux adjtimex manual](https://man7.org/linux/man-pages/man2/adjtimex.2.html)

## What was measured

- **In the guest**, ftrace records the POSIX timer's exact deadline, local timer interrupt entry and exit, callback entry, scheduler wakeup and entry into the application. The application publishes its signal number to shared memory. Both guest CPUs reported `lapic` as their clock-event device and `kvm-clock` as their clocksource. In the programming trials, two additional guest probes record the deadline passed to `clockevents_program_event` and the count passed to `lapic_next_event`. The guest selftest binary and its original pass/fail calculation are common to the trials.
- **In WSL**, a private host ftrace instance follows the two QEMU vCPU threads. The collector maps each Ubuntu thread ID to the corresponding WSL kernel trace ID before installing the filters. It records virtual LAPIC register writes, KVM software timer arms and expiries, interrupt acceptance and injection, guest entry and exit, and host scheduler wakeups and switches. Non-target host task identities are removed from the saved trace. The host timer object, software-timer state, vCPU and programmed count identify the host timer. The guest callback CPU and the enclosing interrupt identify the guest endpoint. The report retains missing and ambiguous joins.
- **Across clocks**, the host trace uses `mono_raw`. A host sampler brackets reads of WSL `CLOCK_MONOTONIC` with `CLOCK_MONOTONIC_RAW` reads approximately every 100 ms. The time elapsed on RAW from a host timer arm to its firing is directly observed. Translating a programmed MONOTONIC timestamp onto the RAW timeline uses local interpolation. Source-side port markers and independent Windows QPC receipt times provide a cross-check. The shared-memory write timestamps the application's first observable action without socket forwarding.
- **For scheduling**, switching out after `HLT` and sleeping while waiting for a timer is distinct from becoming runnable and waiting to be dispatched. The per-signal table accounts for time in each state between the external deadline and estimated callback entry. The guest-to-host alignment uses a synchronous port marker for each signal. The reported runnable-time window is the conservative common overlap allowed by that marker.

Linux uses a clocksource to measure elapsed time and a clock-event device to request an interrupt. For the guest's one-shot LAPIC count, the WSL KVM implementation converts the count into a duration, adds that duration to the host monotonic time, and arms an absolute host hrtimer. Reading the host timer deadline and expiry in that same domain shows whether WSL serviced its own programmed deadline promptly. Comparing elapsed time against WSL RAW and Windows QPC shows how long the application actually waited. [Linux clock sources and clock events](https://docs.kernel.org/timers/timekeeping.html) · [WSL 6.6.87.2 KVM LAPIC implementation](https://github.com/microsoft/WSL2-Linux-Kernel/blob/linux-msft-wsl-6.6.87.2/arch/x86/kvm/lapic.c#L1839-L1949)

## Reproduce on this setup

Prepare the Ubuntu kernel and selftests as in [the project guide](README.md) and the shared-memory witness as in [the guest tracing guide](TRACING.md). Build the two extra guest images from the project directory in Ubuntu WSL.

```bash
lab=${LAB_DIR:-"$HOME/ubuntu-kernel-timers-lab"}
for kind in delivery delivery-program; do
    TRACE_GUEST="$kind" GUEST_IMAGE="$lab/trace/guest-$kind.cpio.gz" bash scripts/pack-guest.sh
done
```

From the project directory in Windows PowerShell, run one VM at a time. The launcher uses WSL root for a temporary private tracing instance and runs QEMU under the default WSL account. To override the distribution or account, add `--distro` or `--linux-user` and their values to `$launch` as shown in the [guest tracing guide](TRACING.md#reproduce-on-this-setup). For custom paths, set the PowerShell environment variables below to absolute Linux paths. Use a fresh results directory.

```powershell
$launch = @()
if ($env:LAB_DIR) { $launch += @('--lab-dir', $env:LAB_DIR) }
if ($env:QEMU_BIN) { $launch += @('--qemu-bin', $env:QEMU_BIN) }
$out = 'results-host-new'
$trials = @("$out/kvm-clock/rep1", "$out/programmed/rep1", "$out/programmed/rep2", "$out/programmed/rep3")
foreach ($trial in $trials) {
    $kind = if ($trial -like '*/programmed/*') { 'delivery-program' } else { 'delivery' }
    python -B trace/run-windows.py kvm-clock $trial --kind $kind @launch
    if ($LASTEXITCODE -ne 0) { throw "Capture failed for $trial" }
}
foreach ($trial in $trials) {
    python -B trace/lapic-timers.py $trial
    if ($LASTEXITCODE -ne 0) { throw "Timer reconstruction failed for $trial" }
    python -B trace/analyze-delivery.py $trial
    if ($LASTEXITCODE -ne 0) { throw "Signal reconstruction failed for $trial" }
}
python -B trace/report-delivery.py $out $trials
python -B trace/plot-delivery.py $out
```

Each successful trial retains its unchanged machine inputs, guest and scoped host traces, vCPU map, trace-loss statistics, original selftest verdict, clock samples and all five signal observations. `host-lapic.tsv` lists the reconstructed KVM LAPIC timer firings. `delivery-wakes.tsv` selects the candidate firings for each guest signal and records the uncertainty of the time alignment.

The accepted dataset contains one interrupt-tracing boot and three programming boots, all with complete marker streams and zero recorded buffer loss. An initial attempt used the distribution's thread IDs instead of WSL's kernel IDs and missed a Windows calibration marker. Two early programming runs overflowed a host trace buffer. These attempts are archived and excluded. The final collector verifies the vCPU mapping and stops at the last marker, before the VM transfers its serial results. [Initial mapping attempt](results/host-delivery/kvm-clock/pilot-unmapped/host-vcpus.tsv) · [First buffer-loss record](results/host-delivery/programmed/rep1-incomplete-ring/host-trace-stats.txt) · [Second buffer-loss record](results/host-delivery/programmed/rep2-incomplete-ring/host-trace-stats.txt)
