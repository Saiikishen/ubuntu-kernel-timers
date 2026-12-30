# TimerLab clock and regression checks

**The WSL2 delay recurred.** Both guest time and host RAW brackets placed 32 of 72 waits across the 40 ms limit. The stock kernel accounted for one and the minimal kernel for 31. Only one of 36 matched pairs qualified for a vote. No case had enough evidence to establish a repeatable kernel regression. A separate controlled change to the kernel produced a clear regression.

All 26 new boots ran under QEMU/KVM on one WSL2 boot. The [audit](audit.json) is computed from the marker files, per-wait clock samples and interrupt counts. The Windows signal data comes from the [earlier six-boot periodic study](../../TRACING.md).

## Four comparisons and a sleep control

Each one-shot comparison used three rounds of two fresh guests. Each guest requested a one-second timer in 12 clock and mode combinations. The median change is the median of all 36 paired differences, including excluded observations. A vote requires a separate evidence check.

| Baseline → candidate | Misses per 36 | Median change | Eligible pairs | Detector |
| --- | ---: | ---: | ---: | --- |
| [Stock → historical minimal](original/report.md) | 1 → 31 | +59.911 ms | 1/36 | [Inconclusive](original/regression/report.md) |
| [Control → 60 ms patch](delay/report.md) | 0 → 36 | +60.002 ms | 18/36 | [Regression](delay/regression/report.md) |
| [Control → NO_HZ_FULL](full/report.md) | 0 → 0 | +0.079 ms | 33/36 | [No regression detected](full/regression/report.md) |
| [Control → PM](pm/report.md) | 0 → 0 | −0.229 ms | 32/36 | [Inconclusive](pm/regression/report.md) |

The similar first two medians illustrate why the detector checks clock quality. The first comparison was dominated by a slow clock. In the injected trial the qualifying pairs alone had a median increase of **60.012 ms**. Seven of 12 clock and mode combinations gave at least two qualifying slowdown votes. Five lacked enough usable repetitions. The PM comparison had only one eligible CLOCK_TAI absolute pair. Its other eleven cases were unchanged.

The [two additional sleep boots](sleep/report.md) compared stock with a port-enabled minimal build. Both passed all 60 groups. The largest mean excess was 1.341 ms on stock and 3.442 ms on minimal. Outer markers supported 30 passes per guest. The relative groups have only inner bounds. These boots had near-normal one-second clock rates and cannot establish sleep behaviour during the slowdown.

## How a slow host clock can delay a real signal

During the failing run, [adjtimex -p](original/adjtimex.txt) showed tick 9167 µs with frequency −2184533 in **122 of 177 samples**. This observer joined during round one. The separate, higher-rate [host sampler](original/01-oneshot-custom/host-clock-pairs.tsv) covered the waits. With the nominal 10000 µs tick, the expected rate is

```text
adjusted / raw ≈ 9167 / 10000 + (−2184533 / 65536) / 1000000
               ≈ 0.9166667
one adjusted second ≈ 1.090909 raw seconds
```

For waits where every sampled tick was 9167, the measured median rate was 916.667 ms per raw second on both sides. **Stock missed 1 of 23 such waits and minimal missed 22 of 22.** This subset describes each guest separately. Their wait windows did not always overlap. The 90.909 ms estimate assumes an uninterrupted full-second countdown at a constant rate.

On the matching WSL release the x86 KVM master clock follows raw time, while KVM initializes the software LAPIC hrtimer on CLOCK_MONOTONIC. See [KVM timekeeping](https://github.com/microsoft/WSL2-Linux-Kernel/blob/linux-msft-wsl-6.6.87.2/arch/x86/kvm/x86.c#L2301-L2312) and [LAPIC initialization](https://github.com/microsoft/WSL2-Linux-Kernel/blob/linux-msft-wsl-6.6.87.2/arch/x86/kvm/lapic.c#L2875). The QEMU HPET counter follows its virtual clock. In this running KVM configuration without instruction counting, the virtual clock advances with the adjusted host monotonic clock. The local QEMU revision was f9587d4045c67cd0d8d8bdcd5d0bb5b6b395b63c. The path runs through hw/timer/hpet.c at line 160, util/qemu-timer.c at line 656, system/cpu-timers.c at line 80 and include/qemu/timer.h at line 842. A guest reading HPET can therefore see one elapsed second while more than a second passes on the raw time scale. Other timer delivery paths and QEMU modes need separate checks.

The earlier [trace of the clock writer](../../TICK-NSLEEP.md) identified chronyd changing the tick. The [clock offset investigation](../../CLOCK-OFFSET.md) found competing clock corrections. The new capture samples state and never sets the host clock. It does not establish the writer of every change.

## Windows cross-check

These are the five periodic signals per boot from [shared-wakes.tsv](../trace-upstream/shared-wakes.tsv). The three count columns apply the 40 ms threshold to the guest handler, the lower bound for the handler's shared-memory store in host RAW time, and the Windows QPC receipt time. The periodic schedule is anchored once, so drift can accumulate over signals.

| Clock | Boot | Guest late | RAW late | Windows late receipts | Maximum receipt excess |
| --- | ---: | ---: | ---: | ---: | ---: |
| kvm-clock | 1 | 4 | 4 | 4 | 91.376 ms |
| kvm-clock | 2 | 4 | 4 | 4 | 76.268 ms |
| kvm-clock | 3 | 3 | 3 | 3 | 91.490 ms |
| HPET | 1 | 0 | 2 | 2 | 145.609 ms |
| HPET | 2 | 0 | 5 | 5 | 360.750 ms |
| HPET | 3 | 0 | 5 | 5 | 455.324 ms |

In HPET boot 3, signal 5, the selftest measured 0.557 ms excess. The shared store was **454.766–455.451 ms** late in RAW time. Windows received the marker 455.324 ms late. Pipe and scheduling latency can delay receipt. The shared-store observation supplies separate evidence of a late handler. QPC and the virtual clocks can share underlying hardware.

The [new QPC observer](qpc.tsv) bracketed WSL reads **later on the same boot**, after the slow original comparison. Across 540 samples and about 273.528 seconds, RAW advanced 999.9981–1000.0023 ms per QPC second and MONOTONIC advanced 999.9841–999.9883. The tick ranged from 9988 to 10049. This checks the recovered rate. There is no simultaneous Windows observation of the fresh 9167 µs interval.

## What the kernel comparison established

The historical Ubuntu package reports 6.8.0-155-generic and the minimal image reports 6.8.12-timerlab. The minimal build used Ubuntu linux-source-6.8.0 version 6.8.0-155.155, whose Makefile reports 6.8.12. The package ABI string alone cannot establish a difference in source. Distribution build steps, configuration and compiler differences remain confounded.

The control, full, pm and delay images share the pinned Ubuntu source and toolchain. The control adds `CONFIG_X86_IOPL_IOPERM` for the sleep probe. The [delay patch](https://github.com/Saiikishen/ubuntu-kernel-build/blob/dbea6aaa3394ba24eb9d7804d199e42c6b51179c/experiments/oneshot-delay.patch) moves one-shot expiry for the named probe by 60 ms. It tests detection of later expiration without simulating KVM delivery latency. The guests ran with `nohz=off` in this trial to reduce idle effects. The other trials used default idle behaviour. The full variant selects `NO_HZ_FULL` and its dependencies without a `nohz_full=` CPU list. The PM variant enables `PM` and `BLK_PM`. Compare the [image and config digests](https://github.com/Saiikishen/ubuntu-kernel-build/blob/dbea6aaa3394ba24eb9d7804d199e42c6b51179c/results/clock-controls/SHA256SUMS) against the kernel hashes in each guest's host manifest. The [builder recipe](https://github.com/Saiikishen/ubuntu-kernel-build/blob/dbea6aaa3394ba24eb9d7804d199e42c6b51179c/experiments/README.md) records the compiler package revisions and configuration changes.

The historical comparison recorded 683, 644 and 639 local timer interrupts on stock versus 149, 161 and 152 on minimal across the test windows. More interrupts could shorten the last countdown through reprogramming. The [earlier matched trace](../oneshot/report.md) had a median final countdown of 317 ms versus 986 ms. Aggregate counts cannot demonstrate individual rearms. When clock rates later settled, both configuration comparisons passed all deadlines. The [idle stress controls](../stress/report.md) also passed on a different host boot. **The responsible configuration difference remains unknown.** A useful next experiment would repeat these config pairs during a natural slowdown with per-countdown LAPIC tracing, then repeat on independent Linux hardware. Neither is available in these captures.

## Bounds and exclusions

The serial order is S, guest start read, s, arm, handler entry, e, guest end read, E. The probe waits for the UART transmitter to drain. On the tested synchronous QEMU serial path, the inner interval runs from the end of the host s write to the start of e. The outer interval runs from the start of S to the end of E. Subtracting one second from each yields lower and upper bounds for the instrumented wait. All 288 new one-shot guest values fell inside the brackets. In the original-kernel comparison, the closest missed lower bound was 40.281 ms and the largest passing upper bound was 36.785 ms. Probe operations inside the measured interval can still add time.

The detector requires overlapping inner intervals and a host-supported change. At the default 2 ms sensitivity the two adjusted rates must each be within 1 ms per RAW second of 1000 and within 1 of each other. This rejects 35 pairs from the original comparison on rate alone. Eight pairs also lacked overlap. Exclusions can overlap. Diagnostic evidence of a slowdown remains useful even when those pairs cannot vote. See [decision rules](../../USAGE.md#check-for-kernel-regressions) and [historical limitations](../oneshot/README.md).

The two QEMU processes used disjoint Linux CPU masks, swapped on round two. See each linux-host.json and per-boot cpu-set.txt. Masks apply to the VM process and its threads. They do not reserve cores or pin Windows processors. Some builds and pairs ran concurrently, including the injected and sleep studies and the two config studies. This was a shared laptop under WSL2. The change in host clock state across batches rules out directly ranking their medians.

## Replay without a VM

From the revised TimerLab source tree, use Python 3.10 or later. The regression commands below deliberately return different exit codes. Each reads the raw recordings and writes a fresh report.

```sh
python -B experiments/clock-review/audit.py
python -B timerlab.py regress results/clock-review/original --fail-on-regression  # 3
python -B timerlab.py regress results/clock-review/delay --fail-on-regression     # 1
python -B timerlab.py regress results/clock-review/full --fail-on-regression      # 0
python -B timerlab.py regress results/clock-review/pm --fail-on-regression        # 3
python -B timerlab.py analyze results/clock-review/sleep
```

## Reproduce on Linux

Follow [Linux preparation](../../LINUX.md) with the current sources to rebuild the probes. Build the four images using `experiments/build-controls.sh` in the separate kernel builder. Set `images` to its output directory, `old` to the historical minimal image and `lab` to the freshly prepared Linux lab. Select CPU masks allowed on your host. The examples assume Bash, with a separate temporary baseline directory that leaves the stock kernel intact. For WSL2 include `--allow-wsl` as shown. Remove that flag for an independent Linux host.

```bash
lab=${LAB_DIR:-"$HOME/ubuntu-kernel-timers-lab"}
old="$HOME/ubuntu-kernel-build-output/bzImage"
: "${images:?Set images to the directory printed by build-controls.sh}"
pair=$(mktemp -d "$HOME/timerlab-pair.XXXXXXXX")
mkdir "$pair/baseline"
cp "$images/control" "$pair/baseline/vmlinuz"
ln -s "$lab/trace" "$pair/trace"

base=(python3 -B timerlab.py run --host linux --allow-wsl --compare)
shots=(--workload oneshot --shots-only --repeat 3)
"${base[@]}" "${shots[@]}" --lab-dir "$lab" --custom-kernel "$old" --pin-cpus 2,4:8,10
"${base[@]}" "${shots[@]}" --lab-dir "$pair" --custom-kernel "$images/delay" --pin-cpus 2,4:8,10 --nohz-off
"${base[@]}" "${shots[@]}" --lab-dir "$pair" --custom-kernel "$images/full" --pin-cpus 0,6:12,14
"${base[@]}" "${shots[@]}" --lab-dir "$pair" --custom-kernel "$images/pm" --pin-cpus 2,4:8,10
"${base[@]}" --workload nsleep --pair-nsleep --lab-dir "$lab" --custom-kernel "$images/control" --pin-cpus 1,6:12,14
```

The Linux runner already samples adjtimex in read-only mode. For the extra human-readable series, run `adjtimex -p` once per second during capture. On Windows, start `python -B experiments/clock-review/qpc.py runs/windows-clock.tsv --samples 540` **before** the VM pair from a separate terminal to cover the same interval. Use a new output name each time. The observer brackets WSL clock reads with Windows performance counter readings. It cannot timestamp individual guest signals. No command here forces the host to slew.
