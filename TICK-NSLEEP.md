# Who changes WSL’s clock tick, and how does that affect nanosleep?

The [earlier host trace](HOST-DELIVERY.md) found that a virtual timer counting down on WSL’s adjusted monotonic clock could run long against an external clock. This experiment observes the writer of the clock adjustment and follows a different kernel API, `clock_nanosleep`, from the original Ubuntu selftest into KVM.

## The process changing the tick

WSL’s time synchronization daemon, **`chronyd`**, requested a **9,167 µs** kernel tick with `ADJ_TICK | ADJ_FREQUENCY` (mode `0x4002`). At WSL RAW time **246.677044 seconds after boot**, the kernel applied the new value in the context of `chronyd`, kernel task ID 259. The preceding applied value was **10,000 µs**. Separate read-only queries sampled 10,000 µs before the write and 9,167 µs after it. This particular transition occurred just after the first guest's measurement window. The independent per-boot tick samples show the settings during the actual sleeps. [Trace and readbacks](results/tick-nsleep/discipline/README.md)

Over 12 minutes the host recorded **176 tick writes**, all from that same `chronyd` task, including **seven direct 10,000 → 9,167 µs transitions**. Twenty writes occurred during the first guest's measured one-second calls. The chronological join records each write and the corresponding sleep. [All tick writes](results/tick-nsleep/discipline/tick-writes.tsv) · [Writer events joined to sleeps](results/tick-nsleep/kvm-clock/rep1/writer-during-sleep.tsv)

WSL 2.6.3’s startup code configures chrony to use the Hyper-V precision hardware clock. In this WSL boot, `chronyc sources` selected `PHC0`, the device identified itself as `hyperv`, and chrony estimated that the system clock was **1.35 seconds ahead** of its modeled reference. The observed coarse tick and fine frequency yielded about **916.67 adjusted milliseconds per raw second**, consistent with chrony 4.1’s default maximum slew of one twelfth. A later trace measured the device directly and identified Ubuntu's network time service stepping WSL wall time forward between chrony's corrections. [Clock steps and original-boot evidence](CLOCK-OFFSET.md) · [Daemon status](results/tick-nsleep/discipline/chrony-status.txt) · [WSL source configuration](https://github.com/microsoft/WSL/blob/2.6.3/src/linux/init/main.cpp#L3557-L3572) · [chrony 4.1 documentation](https://chrony-project.org/doc/4.1/chrony.conf.html#maxslewrate)

## Does this explain the nanosleep failures?

**The evidence supports clock stretch in four of seven failing groups.** The earlier analysis attributed all five first-boot failures to clock stretch. Reanalysis of the same two boots leaves three failures inconclusive. The original guest measurements and TAP verdicts are unchanged.

The stock Ubuntu guest ran 19 groups of ten one-second sleeps. Seven groups exceeded the 40 ms mean excess limit. The other twelve passed. All 190 sleeps matched a final KVM timer, and 180 had a unique candidate interrupt injection. The other ten had multiple candidates. Reconstructing each group from the programmed deadlines and observed loop overhead reproduced all 19 verdicts within **0.547 ms** of the measured means. That agreement tests the reconstruction. Attributing a failure to clock stretch requires additional checks.

These single-kernel traces deliberately retain periods of clock adjustment to study its effect. A rate of 916.67 ms per RAW second differs from nominal by 83.33 ms/s. That exceeds the [paired one-shot regression check](lab/latency_regression.py)'s maximum tolerance of 5 ms/s. These observations cannot establish that one kernel is slower than another.

### What the clocks recorded

Each number below is the mean excess in milliseconds per sleep. The RAW column shows the only defensible bound on the timed region. Windows QPC measures receipt of the same markers and includes transport and scheduling delay. It provides a second observation, with no guaranteed bound on the underlying sleep.

| Boot | Clock and mode | Guest | WSL RAW | Windows QPC | Reconstructed | Clock stretch |
|---|---|---:|---:|---:|---:|---|
| 1 | Realtime, relative | 56.521 | ≥56.512894 | 56.514 | 56.190 | Supported |
| 1 | Monotonic, relative | 64.538 | ≥64.529053 | 64.528 | 64.273 | Supported |
| 1 | Boottime, relative | 50.564 | ≥50.553183 | 50.553 | 50.018 | Supported |
| 1 | Realtime alarm, relative | 60.117 | ≥60.103309 | 60.112 | 59.764 | Inconclusive |
| 1 | Boottime alarm, absolute | 49.268 | ≤49.486664 | 49.544 | 48.817 | Inconclusive |
| 2 | Boottime, absolute | 43.652 | ≤43.833632 | 43.883 | 43.411 | Inconclusive |
| 2 | TAI, relative | 69.758 | ≥69.748194 | 69.759 | 69.536 | Supported |

The five relative groups have markers **inside** the guest's timed loop. The interval from the first start marker to the final end marker is a lower bound on the complete instrumented loop. All five exceeded 40 ms on RAW and Windows, and the individually timed calls also averaged more than 40 ms late. The two absolute groups have markers **outside** each pair of guest clock reads. A vCPU pause between a marker and a read can inflate either external interval. A long upper bound cannot establish a late sleep.

For attribution, TimerLab subtracts the mean estimated stretch of the final countdowns from **both** the measured and reconstructed means. Both means must originally exceed 40 ms, and both signed residuals must lie between 0 and 40 ms inclusive. This is a sensitivity check that holds other delays fixed. A negative residual signals model overshoot. It cannot establish an early timer.

For example, the first boot's relative realtime alarm measured 60.117418 ms late with 64.022903 ms of estimated stretch. Subtracting the estimate gives **-3.905485 ms**. The external readings support a delayed loop, but the model overcorrects it. The absolute boottime alarm also has a negative reconstructed residual of **-0.000627 ms**. TimerLab retains even that small negative value.

[Boot 1 clock groups](results/tick-nsleep/kvm-clock/rep1/nsleep-clock-groups.tsv) · [Boot 1 countdowns](results/tick-nsleep/kvm-clock/rep1/nsleep-tick-countdowns.tsv) · [Boot 2 clock groups](results/tick-nsleep/kvm-clock/rep2-repeat/nsleep-clock-groups.tsv) · [Boot 2 countdowns](results/tick-nsleep/kvm-clock/rep2-repeat/nsleep-tick-countdowns.tsv)

### How closely does the tick predict an individual countdown?

During one absolute boottime-alarm sleep, KVM programmed a **999.902 ms** countdown on WSL MONOTONIC. The observed tick and frequency predicted that the countdown would take **90.900 ms extra** on WSL RAW. It actually took **90.908 ms extra**. The WSL timer base was about 5 µs past its own deadline when the timer fired. Across the 55 first-boot countdowns bracketed by samples of the same 9,167 µs setting and fine frequency, the median absolute error of that rate prediction was about **0.012 ms**. This compares the host countdown with the host clock model. The absolute guest group's attribution remains inconclusive. [Reconstructed group means](results/tick-nsleep/kvm-clock/rep1/nsleep-countdown-report.md)

### When instrumentation can change the verdict

In a [separate nested Ubuntu control](results/linux-kvm/ubuntu-sleep/report.md), the relative `CLOCK_BOOTTIME_ALARM` loop failed at **40.197104 ms** of mean excess. The ten individually timed sleep calls averaged **34.084275 ms** late. Two calls exceeded 40 ms. The test applies its threshold to the mean.

The guest's two marker brackets averaged **6.069166 ms combined per call**. Subtracting those intervals from the loop mean leaves **34.127938 ms**. The rest of the difference from the inner mean is about 0.044 ms of other loop work. The host recorded only **0.132498 ms** on average for the two QEMU port logfile writes together. The wider guest brackets include VM exits, port emulation and any scheduling delay. This trace cannot separate those contributions. [Individual samples](results/linux-kvm/ubuntu-sleep/01-nsleep-baseline/nsleep-clock-samples.tsv) · [Guest marker placement](trace/nsleep-markers.h) · [QEMU timestamps](trace/qemu-stamp.c)

TimerLab preserves the probe's `FAIL` and reports **INCONCLUSIVE** for this control. Removing the probe can change scheduling. Only an uninstrumented repeat can test what happens without the writes.

![Measured and predicted one-second group means across both traces, with the periodic versus default guest control](results/tick-nsleep/nsleep-latency.png)

### Independent guest idle-tick control

Two separate boots ran the identical lighter-weight guest image and binary, without kernel tracing overhead. The only boot argument that differed was `nohz=off`, which keeps the guest scheduler tick running while its CPUs are idle. The WSL tick was 9,167 µs in more than 95% of the timestamp samples in both measurement windows.

| Guest setting | Supported clock cases | Highest mean excess in the selftest | Guest local timer IRQs per second, both vCPUs |
|---|---|---:|---:|
| Default idle tick behavior | 6 failed | 77.147 ms | 17.1 |
| Periodic scheduler ticks | 6 passed | 0.542 ms | 2,004.8 |

With more frequent interrupts, the guest can check its deadlines more often despite the slow WSL clock. The measured cost in this control was about **117 times as many local timer interrupts per second**. The comparison used one boot per setting. Source-side WSL timestamps and guest verdicts were complete in both. The default control's Windows receiver missed its initial calibration byte, so its Windows measurements were excluded. [Control inputs and results](results/tick-nsleep/controls/report.md) · [Linux idle tick documentation](https://docs.kernel.org/timers/no_hz.html)

## How the nanosleep comparison works

- The instrumented binary uses the matching Ubuntu `6.8.0-155.155` source. It preserves the support checks, loop lengths, original clock reads, early returns and TAP verdicts. Each clock progresses through 10 ns, 1 µs, 100 µs, 10 ms and 1 s requests. The relative test measures a batch of ten calls. The absolute test averages the excess of ten individual calls over their targets. A mean greater than 40 ms fails the clock case. A relative failure ends that case before its corresponding absolute group.
- For every actual sleep, the guest brackets the call with start and end port markers. QEMU timestamps them on WSL RAW, Windows timestamps receipt on QPC, and a separate WSL process samples the adjusted clock, the raw clock, the tick and the fine frequency. Comparing individual calls with the relative batch reveals time spent in markers and other loop work.
- For the one-second requests, the guest traces the test task’s wakeup, the enclosing local timer interrupt, the final clock-event target and the LAPIC count. WSL traces KVM programming that same count on the same vCPU and the corresponding host timer firing. The host archive stores scoped KVM events, mapped thread IDs and loss statistics. Ambiguous interrupt-vector matches are reported separately from exact timer-count matches.
- The programmed deadline on WSL MONOTONIC is translated into RAW with contemporaneous clock samples. The countdown estimate also accounts for the guest clock-event target: a shared per-CPU hardware timer can have been programmed for an event earlier than the application's sleep deadline. Only the final programmed interval may account for the late wake. The difference between RAW and MONOTONIC over a whole one-second call can therefore be larger than the lateness. The reports also evaluate intervals where samples immediately before, inside and after the countdown agreed on the tick and fine frequency.

The experiment observed the host clock without adjusting it or restarting the time service. All guest trials used the same stock Ubuntu kernel, QEMU/KVM, two virtual CPUs and `kvm-clock`. The idle-tick control changes only a disposable guest boot parameter within its pair. These observations concern this nested VM. Native WSL sleeps follow a different timer path.

### Capture notes

An initial second-boot attempt lost its guest archive when a launcher was edited during serial transfer and is excluded. Long-running launchers now read their complete script at startup. The replacement boot recorded a watchdog message interleaved with the base64 archive during output. The extractor removed the identifiable console message, verified the complete gzip CRC and size, and recovered all 23 original guest files. The raw serial transcript is retained. Both fully traced boots have complete Windows and WSL source marker streams and zero guest or host trace-buffer loss. [Replacement archive integrity](results/tick-nsleep/kvm-clock/rep2-repeat/archive-recovery.txt)

## Reproduce

Run `python3 -B timerlab.py replay` in a checkout to recompute these diagnoses without booting a VM. The generated `report.md` includes the Windows receipt values and signed residuals. The two main archived boots appear as `guest` and `guest-2`. Run `python3 -B timerlab.py analyze results/linux-kvm/ubuntu-sleep` separately for the marker-sensitive nested control.

Use the lab preparation in [the project README](README.md) and [the host tracing guide](HOST-DELIVERY.md). Build both instrumented images in Ubuntu WSL from the project directory.

```bash
lab=${LAB_DIR:-"$HOME/ubuntu-kernel-timers-lab"}
for kind in nsleep nsleep-lite; do
    TRACE_GUEST="$kind" GUEST_IMAGE="$lab/trace/guest-$kind.cpio.gz" bash scripts/pack-guest.sh
done
```

In a separate WSL shell, start a bounded writer trace that overlaps the VM experiments. Use a new output path. The watcher uses a private ftrace instance, filters for tick writes at kernel entry, records the applied state and samples the two host clocks. It removes its probes and instance on exit.

```bash
sudo python3 -B trace/tick-writer.py results-nsleep-new/discipline --seconds 720
python3 -B trace/analyze-tick-writer.py results-nsleep-new/discipline
```

Run the following from the same project directory in Windows PowerShell. Use the same WSL distribution and non-root lab account as in the image build. The launcher detects the defaults. For overrides, add `--distro` or `--linux-user` and their values to `$launch` as shown in the [guest tracing guide](TRACING.md#reproduce-on-this-setup). Set the optional PowerShell environment variables below to absolute Linux paths.

```powershell
$launch = @()
if ($env:LAB_DIR) { $launch += @('--lab-dir', $env:LAB_DIR) }
if ($env:QEMU_BIN) { $launch += @('--qemu-bin', $env:QEMU_BIN) }
$root = 'results-nsleep-new'
$trials = @("$root/kvm-clock/rep1", "$root/kvm-clock/rep2")
foreach ($trial in $trials) {
    python -B trace/run-windows.py kvm-clock $trial --kind nsleep @launch
    if ($LASTEXITCODE -ne 0) { throw "Capture failed for $trial" }
    python -B trace/lapic-timers.py $trial
    if ($LASTEXITCODE -ne 0) { throw "Host timer analysis failed for $trial" }
    python -B trace/nsleep-lapic.py $trial
    if ($LASTEXITCODE -ne 0) { throw "Sleep-to-timer join failed for $trial" }
    python -B trace/nsleep-deadlines.py $trial
    if ($LASTEXITCODE -ne 0) { throw "Guest deadline analysis failed for $trial" }
    python -B trace/analyze-nsleep-clocks.py $trial
    if ($LASTEXITCODE -ne 0) { throw "Selftest verification failed for $trial" }
}
foreach ($arm in @('periodic','default')) {
    $extra = @()
    if ($arm -eq 'periodic') { $extra += '--periodic-tick' }
    python -B trace/run-windows.py kvm-clock "$root/controls/$arm" --kind nsleep-lite @launch @extra
    if ($LASTEXITCODE -ne 0) { throw "Control failed for $arm" }
    python -B trace/analyze-nsleep-clocks.py "$root/controls/$arm"
    if ($LASTEXITCODE -ne 0) { throw "Control verification failed for $arm" }
}
python -B trace/nsleep-controls.py "$root/controls"
python -B trace/nsleep-plot.py $root $trials
python -B trace/analyze-tick-writer.py "$root/discipline" --trial $trials[0]
```
