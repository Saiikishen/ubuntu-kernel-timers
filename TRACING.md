# When did the application actually run?

The earlier tests changed from fail to pass when the guest selected HPET. Those tests measured the deadline and the application's wakeup using the same guest timekeeping system. This experiment adds an observer outside the guest.

The [host-side follow-up](HOST-DELIVERY.md) follows the same periodic signal from the guest's LAPIC timer request through WSL's KVM timer and scheduler to interrupt delivery.

## What the independent clock showed

In the instrumented Ubuntu `set-timer-lat` case, **`kvm-clock` reported genuine late handlers. HPET made the guest test pass while the application continued to miss deadlines measured outside the VM.** Each boot contributed five signals from a one-second periodic timer. The same kernel and selftest binary ran in all six boots. The target's limit was 40 ms. [Selftest verdicts, host bounds and clock calibration](results/trace-upstream/handler-entry.md)

| Guest clocksource | Selftest verdict across 3 boots | Guest maximum per boot | Signals ≥40 ms late by host observation | Host bounds on the worst signal in each boot |
|---|---|---|---:|---|
| `kvm-clock` | 3 failed | 91.18, 76.04, 91.25 ms | 11/15 | 90.65–91.40, 75.94–76.68, 90.53–91.37 ms |
| `hpet` | 3 passed | 1.15, 0.74, 0.67 ms | 12/15 | 144.74–145.64, 360.42–361.17, 454.77–455.45 ms |

With `kvm-clock`, every signal that missed the limit according to the host had already missed it when Linux began its high-resolution timer callback. In boot 1, the first callback started **90.907 ms after its deadline**. The task then took 0.031 ms to reach `sched_waking`, 0.009 ms more to become runnable, and 0.039 ms more to get a CPU. The handler read the clock another 0.188 ms later. The host observed its first shared-memory store **90.646–91.401 ms late**. Across all 15 signals, callback-to-handler time reached at most 0.347 ms in this guest. These traces localize the large delay to the period leading up to callback processing. [Boot 1 kernel and application events](results/trace-upstream/kvm-clock/rep1/stages.tsv) · [Per-signal host observations](results/trace-upstream/shared-wakes.tsv)

With HPET, the third boot's fifth signal was due five seconds after arming. The guest selftest measured **0.557 ms** of lateness for that signal. The host saw the handler's store **454.766–455.451 ms late**, and Windows received its marker 455.324 ms late. The host therefore saw the fifth handler approximately **5.455 seconds** after arming. The delay accumulated over the five periods. Pre- and post-run calibration on that boot showed **916.6–916.7 guest milliseconds** per WSL host second. Across all three HPET boots the elapsed-rate measurements varied, while `kvm-clock` tracked approximately 1,000 guest milliseconds per host second. [Per-signal data](results/trace-upstream/shared-wakes.tsv) · [Paired clock measurements](results/trace-upstream/handler-entry.md#guest-clock-progress-between-calibration-markers)

![Guest-reported and host-observed lateness for all 30 signals of the instrumented Ubuntu selftest](results/trace-upstream/handler-timing.png)

The longer isolated probe gave each clocksource 45 signals across three more boots. With `kvm-clock`, guest and host identified the same 15 signals as late, all already late at callback entry. With HPET, the guest reported zero late signals and the host identified 43. By the fifteenth signal the accumulated delay was about 1.19–1.36 seconds, depending on the boot. These results describe this nested QEMU/KVM-on-WSL environment and this timer workload. [Isolated probe results](results/trace-witness/handler-entry.md) · [Cadence across the three boots](results/trace-witness/report.md#cadence-in-each-clock-domain)

## Setup

Every measured boot used the stock Ubuntu `6.8.0-155-generic` kernel. QEMU 11.1.50 ran under KVM in WSL with two virtual CPUs and the `Nehalem-v1` model. The kernel command line requested either `kvm-clock` or `hpet`. The guest saved its active clocksource before and after every run. Within each cohort the VM settings, kernel and workload binaries were held fixed across clocksources.

| Cohort | Workload | Measurements per clocksource |
|---|---|---|
| [Port markers](results/trace/report.md) | Isolated one-second periodic signal, one pinned thread waiting in `sigsuspend` | 3 boots × 15 signals |
| [Shared-memory probe](results/trace-witness/handler-entry.md) | Same isolated workload, with an observable store at the start of each handler | 3 boots × 15 signals |
| [Instrumented upstream selftest](results/trace-upstream/handler-entry.md) | Ubuntu's pinned `set-timer-lat.c`, through its relative periodic monotonic case | 3 boots × 5 signals |

The upstream experiment retained the preceding test cases, the original CPU affinity policy, the `sleep(1)` loop, the original handler clock read, and the original maximum-lateness calculation. It added observation hooks and stopped after the selected case. The original target verdict is in `upstream-output.txt`. The probe process exit code indicates whether it completed data collection. The earlier `nsleep-lat` failure exercises a different API and remains a separate question.

One HPET selftest attempt produced all kernel and shared-memory observations but delivered only 15 of the first 16 calibration bytes to Windows. The receiver rejected it. The table and graph use its fresh, complete replacement. [Archived incomplete capture](results/trace-upstream/hpet/rep2-incomplete-windows/host-clock.json)

## How the measurements work

1. **Find the kernel deadline.** Linux ftrace records the high-resolution timer armed by `timer_settime` and its expected expiration. For signal number *n*, compare against the original arming time plus *n* seconds. A delay that grows across signals is lateness relative to a periodic schedule.
2. **Trace the path to userspace.** Record `hrtimer_expire_entry` (the kernel starts the timer callback), `sched_waking` and `sched_wakeup` (the target wakes and becomes runnable), `sched_switch` (the scheduler selects it), and the application's signal-handler timestamp. These intervals are in the guest's monotonic clock domain. The parser checks trace loss, process identity, callback type, arming deadline, and periodic rearming. Early boots can mask timer addresses. The parser uses the callback, process, deadline and event sequence to associate periods, and retains ambiguity in the detailed rows.
3. **Bound actual application activity.** A store near the start of the handler publishes the signal number to an aligned word in a QEMU shared-memory PCI device. On the WSL host a separate process polls that word using `CLOCK_MONOTONIC_RAW`. The last observation of the old value and the first observation of the new one bracket when the new value became visible. Separate arm flags and synchronously observed port writes bracket when the timer was armed. Subtracting those intervals gives a lower and upper bound on the store's lateness without synchronizing the guest and host clock origins.
4. **Cross-check with Windows.** The guest emits a byte near handler entry. QEMU timestamps the synchronous write to that device's logfile on the WSL side. Windows timestamps receipt of the same marker over loopback with `QueryPerformanceCounter`. The Windows path includes socket and receiver scheduling. The shared-memory store supplies the tighter entry bound. Calibration bytes at the beginning and end help compare the rates of the clocks.

The first shared store is an observable instruction in application code. The probe does not supply independent host timestamps for the hardware interrupt, kernel callback, or every task switch. Host userspace and Windows are separate from the guest timekeeping path, but both run on this one physical computer. [Linux event tracing](https://docs.kernel.org/trace/events.html) · [Windows performance counter](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps)

Selecting HPET chooses the guest's reference for elapsed time. Linux uses a separately selected clock-event device to request timer interrupts. Identifying where the delay first entered the virtual interrupt path would require observing that path on the host and in the guest. [Linux clock sources and clock events](https://docs.kernel.org/timers/timekeeping.html)

## Reproduce on this setup

Prepare the lab as described in [the project README](README.md). From the project directory in Ubuntu WSL, run `bash trace/prepare.sh` to build the guest probes, WSL timestamp shim and trace images. Set `LAB_DIR` in WSL to change the default build directory `~/ubuntu-kernel-timers-lab`.

From the project directory on Windows, invoke the launcher once per new trial. It starts the Windows receiver, launches QEMU under the normal WSL user with KVM group access, and collects the guest archive. Use new output directories on reruns.

The launcher uses the default WSL distribution and its default non-root account. To select a different environment, put `'--distro', 'Ubuntu-24.04'` or `'--linux-user', 'your-account'` in the `$launch` array. For a custom lab or QEMU build, set `$env:LAB_DIR` and `$env:QEMU_BIN` in PowerShell to the same absolute Linux paths used in WSL. The example passes those values through `--lab-dir` and `--qemu-bin`.

```powershell
$launch = @()
if ($env:LAB_DIR) { $launch += @('--lab-dir', $env:LAB_DIR) }
if ($env:QEMU_BIN) { $launch += @('--qemu-bin', $env:QEMU_BIN) }
$out = 'results-new'
foreach ($kind in @('markers', 'witness', 'upstream')) {
    $folder = @{ markers='trace'; witness='trace-witness'; upstream='trace-upstream' }[$kind]
    $trials = @('kvm-clock/rep1','hpet/rep1','hpet/rep2','kvm-clock/rep2','kvm-clock/rep3','hpet/rep3')
    if ($kind -eq 'upstream') {
        $trials = @('hpet/rep1','kvm-clock/rep1','kvm-clock/rep2','hpet/rep2','hpet/rep3','kvm-clock/rep3')
    }
    foreach ($trial in $trials) {
        python -B trace/run-windows.py ($trial.Split('/')[0]) "$out/$folder/$trial" --kind $kind @launch
        if ($LASTEXITCODE -ne 0) { throw "Capture failed for $kind $trial" }
    }
}
python -B trace/summarize.py $out
python -B trace/plot.py "$out/trace-upstream/shared-wakes.tsv" "$out/trace-upstream/handler-timing.png"
```

To inspect a particular signal, use `stages.tsv` for its kernel and application timestamps and the cohort's `shared-wakes.tsv` for its host bounds and Windows marker timestamp. The unprocessed guest trace is in `trace.txt.gz`. The scripts preserve the raw evidence and reject incomplete marker streams, unexpected clocksource changes, and lost trace records.
