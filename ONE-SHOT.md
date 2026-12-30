# Investigating the one-shot timer gap

**In seven archived pairs, the guests reported 60 late waits. The original host probe can independently confirm none of those misses.** Both markers were outside the guest clock reads. A vCPU could pause between a marker and a read, lengthening the host interval without lengthening the measured wait. The outer bounds do support all 108 guest passes. See the [reanalysis](results/oneshot/report.md) and [per-case evidence](results/oneshot/report.json).

The traces suggest a mechanism. When the WSL adjusted clock ran slow, the custom guest often left nearly a full second on the final KVM countdown. The stock guest handled more timer interrupts and typically had a shorter final countdown. Reprogramming a deadline closer to its target could reduce exposure to a slow host clock. The original captures leave that explanation provisional.

This historical study followed the [full comparison](results/v1-comparison/README.md), where one of 12 one-shot cases reached the threshold on stock and all 12 reached it on custom. Those original boots lacked simultaneous host traces. The seven paired runs below used the first version of the marker probe. [New captures](#how-the-new-probe-bounds-a-wait) include two additional markers.

![One-shot delays and final KVM countdowns](results/oneshot/oneshot.png)

## Archived paired results

Each row compares the same six clock IDs with both absolute and relative timers. The guest reports failure when latency reaches 40 ms, the timer fires early, or the signal count differs from one. All 168 one-shots fired exactly once and none fired early. The table counts failures in the 12 one-shot latency checks per boot. It excludes periodic timer cases in the same program.

| Pair | Guest setting | KVM event tracing | Stock failures | Custom failures | Median delay on stock | Median delay on custom |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| 01 | Default | On | 0/12 | 11/12 | 24.872 ms | 89.968 ms |
| 02 | Default | On | 0/12 | 12/12 | 29.17 ms | 89.926 ms |
| 03 | Periodic tick | Off | 0/12 | 0/12 | 0.196 ms | 0.135 ms |
| 04 | Default | On | 0/12 | 12/12 | 29.071 ms | 89.798 ms |
| 05 | Periodic tick | Off | 0/12 | 0/12 | 0.098 ms | 0.073 ms |
| 06 | Default | On | 0/12 | 12/12 | 29.072 ms | 89.79 ms |
| 07 | Default | Off | 1/12 | 12/12 | 27.636 ms | 90.005 ms |

The four traced default pairs reproduced a large gap. Median guest delay was **29.10 ms on stock and 89.88 ms on custom**. The two guests ran concurrently without explicit CPU pinning. We requested stock first in two of the four traced pairs and custom first in the other two. They shared host capacity and their test loops could drift apart. In 42 of 48 matched cases both measured host rates were within 0.5 ms/s of 916.667, with only 9,167 µs ticks sampled. Stock passed and custom failed all 42. Twenty of those pairs had overlapping outer marker intervals, with a median custom-minus-stock difference of 60.82 ms. The markers cannot establish whether the guest waits themselves overlapped.

The `nohz=off` control kept the periodic scheduler tick running during guest idle. The host still had a median rate of approximately 916.667 ms per raw second in these boots. **All 48 control cases passed** and the largest delay was 0.308 ms. This control carries a cost. Summed over two vCPUs, local timer interrupts rose from roughly 10 to 2,001 per second on stock and from roughly 3 to 501 on custom across the full test. The control applies only to these disposable boots.

Pair 07 repeated the [original stock](results/oneshot/07/baseline/timers.tap) and [custom](results/oneshot/07/custom/timers.tap) failure counts with KVM event tracing disabled. The stock failure was an absolute `CLOCK_BOOTTIME_ALARM` delay of 40.586 ms. In the original study it was relative `CLOCK_BOOTTIME`, so the matching count does not identify a single bad clock. Across all five default pairs the stock result was **1/60 failed** and the custom result **59/60 failed**. Median delays were 29.08 and 89.89 ms respectively. The chart combines the five pairs on the left and uses only traced matches on the right.

[Full boot table](results/oneshot/boots.tsv) · [Per-case timings](results/oneshot/cases.tsv) · [Matched clock and mode](results/oneshot/matched.tsv)

## How a slow host clock could add delay

The WSL host measured `CLOCK_MONOTONIC` against `CLOCK_MONOTONIC_RAW`. A 9,167 µs tick plus the observed frequency correction yielded about 0.916667 adjusted seconds per raw second. At that rate a KVM software timer programmed for **M** milliseconds of host MONOTONIC takes approximately **M / 0.916667** milliseconds of raw time. The added time is about **M / 11**. A final countdown of roughly **440 ms** can therefore consume the entire 40 ms allowance. Other costs and clock rate changes can move that boundary.

| Observation in the four traced default pairs | Stock | Custom |
| --- | ---: | ---: |
| Unambiguous host timer candidates | 42/48 | 48/48 |
| Median time from start marker to final arm, RAW | 682.67 ms | 13.80 ms |
| Median final countdown, MONOTONIC | 317.44 ms | 986.12 ms |
| Median estimated extra time from clock rate | 28.86 ms | 89.57 ms |
| Median callback lateness against host MONOTONIC deadline | 7.6 µs | 8.5 µs |
| Median local timer interrupt injections in the VM per one-shot | 17 | 8 |

A guest timer can be reprogrammed for the remaining time as other interrupts occur. The stock guest typically got a much shorter last countdown. Candidate KVM callbacks ran close to their adjusted deadlines even when the guest reported a large delay. Callback lateness in adjusted time alone cannot tell us how much RAW time elapsed between the guest clock reads.

For 47 of the 60 guest misses, a unique timer candidate gave a reconstructed delay of at least 40 ms. Subtracting the modeled stretch from both the guest and reconstructed delays put them below 40 ms. In **23 of those 47** the reconstructed residual was negative, down to about −0.130 ms. The estimate overshot the modeled delay. A negative residual cannot establish an early timer or support the proposed correction. Pair 07 accounts for the 13 misses without KVM event tracing.

**A useful exception** occurred in [pair 01, custom, case 9](results/oneshot/01/custom/oneshot-lapic.tsv). The final countdown was 990.93 ms. WSL started at a 10,000 µs tick. About 668 ms after the timer was armed, [chronyd set it to 9,167 µs](results/oneshot/01/discipline/tick-writes.tsv). Only the remaining part of the countdown ran at the slower rate. The deadline estimate was 29.23 ms late and the actual guest measurement was 29.86 ms, a pass.

## Could extra stock interrupts shorten the countdown?

The stock config enables `CONFIG_PM`. The custom config leaves it disabled. In a separate [stock ftrace run](results/oneshot/activity/oneshot-activity.tsv), the CPU delivering the signal handled 113 earlier local timer interrupts across 12 waits. All 12 windows contained a `pm_suspend_timer_fn` callback. This was a clue and also a potential problem with our instrumentation. The timing markers themselves write to a serial port.

The matching Ubuntu 6.8 source shows why this matters. The serial driver's `__uart_start()` marks the port busy and requests runtime autosuspend (`drivers/tty/serial/serial_core.c`). The port uses a 500 ms delay (`drivers/tty/serial/serial_port.c`), and the runtime power manager adds 25% timer slack (`drivers/base/power/runtime.c`). The [traced timers](results/oneshot/activity/oneshot-pm.tsv) had that exact 125 ms slack and a latest programmed deadline about 625 ms after the test started waiting. When the guest wakes up, the original one-second timer can be programmed again with a shorter remaining interval.

### Controls using the original binary

We removed the extra serial port, timing markers and preload shim. Each guest ran `run_kselftest.sh -t timers:set-timer-lat`. Three pairs kept normal console output and one saved the test output only to a file. We checked the executable and runner hashes against the [original suite](results/v1-comparison/README.md). These are separate controls. The paired one-shot chart excludes them.

| Console and measurement | Stock failures | Custom failures | Stock windows with an earlier same-CPU PM callback |
| --- | ---: | ---: | ---: |
| Original console output, no guest tracing | 0/12 | 12/12 | Unobserved |
| Console output, stock guest tracing | 1/12 | 12/12 | 11/12 |
| Serial devices kept awake, stock guest tracing | 5/12 | 12/12 | 0/12 |
| File output only, stock guest tracing | 4/12 | 12/12 | 0/12 |

The unmodified binary reproduced the gap even with guest ftrace off. In the traced stock run with normal console output, the program's output relay (`tee`) queued the matching runtime PM work item in all 12 windows. The same-CPU PM callback was present in all 11 passing cases. In the remaining case it ran on CPU 1, while CPU 0 delivered the one-shot signal. That [relative realtime case](results/oneshot/native/02/baseline/oneshot-pm.tsv) missed by 60.651 ms. Its last preceding local interrupt was about 338 ms into the wait. The remaining 662 ms divided by 11 gives roughly 60 ms.

Keeping the guest's serial devices awake changed 34 serial-base controls from `auto` to `on` on stock. Custom exposed none. Under the same guest tracing setup and a very similar host rate, the stock PM callbacks disappeared and stock failures increased from 1 to 5. The two largest misses in that run were 87.36 and 87.59 ms. The last preceding local interrupts were only 42.6 and 40.7 ms into their respective waits. [Guest interrupt timing](results/oneshot/native/03/baseline/oneshot-activity.tsv)

As a separate check, we restored the original serial power settings and sent the console copy of the test log to `/dev/null` while preserving the TAP file. The same-CPU PM callbacks were again absent and stock failed four of 12. With normal output the maximum stock delay was 60.65 ms in the traced run. It rose to 87.59 ms with serial autosuspend disabled and 90.94 ms without console output. Each condition had one paired boot, so the effect size remains uncertain.

These controls are consistent with serial autosuspend giving the stock guest another chance to reprogram its timer. Other stock events also interrupted waits, including scheduler ticks and watchdog timers. The single serial-policy change did not reproduce all 12 failures. The results do not establish `CONFIG_PM` or `CONFIG_HZ` as the sole cause.

In the stock serial-awake run a [soft lockup warning](results/oneshot/native/03/baseline/archive-recovery.txt) appeared at guest time 153.18 s during serial export. The last one-shot signal was at 122.25 s and guest tracing ended by about 126.32 s. The original log is retained. The reader removed the interleaved diagnostic from the encoded stream, verified the gzip CRC and size, and recovered all 16 guest files. No trace loss was reported.

The custom guest has no ftrace support and exposes no serial power controls. In the stock trace, the PM count covers only expiries on the CPU delivering the signal, from the timer syscall to the final interrupt. Device identity is inferred from the controlled change and matching timing. The timer tracepoint itself does not name the device. We did not change Windows or WSL power policies.

[Original-binary boots](results/oneshot/native/native-boots.tsv) · [Original-binary cases](results/oneshot/native/native-cases.tsv) · [Serial power settings](results/oneshot/native/03/baseline/serial-power.tsv)

The archive uses `native` to identify the original test binary. These were still QEMU guests on WSL2. They provide no bare-metal Linux control.

## Evidence and limits

- Both guests used the same QEMU binary, KVM, host CPU model, two vCPUs, 1 GiB, matching Ubuntu userspace and the same instrumented test. The images were the original Ubuntu `6.8.0-155-generic` and custom `6.8.12-timerlab` kernels. Each guest reported `kvm-clock` before and after. The original five-second one-shot observation window, timer setup and pass criteria stayed in place.
- The host sampled clock pairs and read-only `adjtimex` values about every 10 ms. A separate private WSL trace identified tick writes. All 224 recorded tick writes came from `chronyd`, including writes that reapplied an existing setting. The largest difference between the outer marker estimate and guest delay was under 0.751 ms. A small difference cannot supply the missing host lower bound.
- The host trace followed TSC deadline MSR writes, KVM software timers, expirations and virtual local timer interrupts. The association required a single matching interrupt and expiry in consecutive 2 ms windows. Six cases with two nearby injections were excluded. The resulting 90 candidates matched all 90 verdicts, with a median absolute difference of 0.210 ms and a maximum of 0.631 ms. This uses the programmed deadline, clock mapping and start marker to reconstruct delay. The end marker helps identify the timer, so this is a retrospective check.
- In 86 candidate intervals with stable sampled tick and frequency settings, the estimated stretch using the settings agreed with the clock interpolation to within 0.006 ms. In four older guest-traced sleep captures, the same association rule selected 318 of 350 reference timers and agreed with all 318. Those used a different timer register and marker path. The new host associations remain estimates.
- These observations share a host and its running clock services. The images differ in build procedure, tick rate (1,000 versus 250 Hz) and preemption settings. Their release strings alone cannot establish different source trees. Later [same-source configuration tests](results/clock-review/README.md#what-the-kernel-comparison-established) ran after the clock rate recovered, leaving the cause of the earlier gap open.
- A host rate of 916.667 ms per RAW second falls outside the [regression detector's clock tolerance](USAGE.md#check-for-kernel-regressions). A slow clock is useful for studying a possible failure mechanism. These runs cannot establish a kernel regression. The later [stress archive](results/stress/README.md) includes 48 passing idle waits on the custom guest with a host rate close to 1,000 ms per RAW second.

## How the new probe bounds a wait

The [guest probe](trace/oneshot-build.py) sends one byte per marker over COM2. It waits for both the driver queue and the emulated transmitter to empty after each write. A failed write or missing confirmation aborts the probe. QEMU timestamps both sides of each marker write using the host's `CLOCK_MONOTONIC_RAW`.

```text
S → guest start read → s → arm timer → signal handler → e → guest end read → E
```

| Host excess delay | Calculation |
| --- | --- |
| Lower bound, inside the reads | `e.before − s.after − 1 second` |
| Upper bound, outside the reads | `E.after − S.before − 1 second` |

An upper bound below 40 ms supports a guest pass. A lower bound of at least 40 ms supports a guest miss. If the interval straddles the threshold, the host verdict is uncertain. A decisive interval on the opposite side of the guest verdict is a conflict. The bounds apply to the instrumented clock reads. Marker cost and the extra serial interrupts can still affect the guest. The [original-binary controls](#controls-using-the-original-binary) help check for this effect.

For a `host_clock_stretch` diagnosis, a guest miss must also have a corroborating RAW lower bound, a unique traced timer candidate and a reconstructed delay of at least 40 ms. Subtracting estimated stretch must leave **both** the guest and reconstructed delays in `[0, 40)` ms. This checks a model that holds other delays fixed.

## Reproduce

### Replay the captures offline

With Python 3.10 or newer, use the v1.1 development command from the checkout.

```sh
python timerlab.py oneshot
```

Open the printed HTML file to filter the paired cases or read the Markdown report for the separate controls. In the historical archive, all 168 `raw_lower_ns` fields are null. All 60 guest failures have an `inconclusive` diagnosis. [Diagnosis rules and JSON fields](USAGE.md#how-timerlab-weighs-the-evidence)

### Capture new pairs

With the [prepared WSL lab](USAGE.md#run-a-live-measurement) and a [second kernel image](USAGE.md#select-a-comparison-kernel), use the checkout on a mounted Windows drive. Rebuild the common guest and marker shim as the ordinary WSL user. The live collector expects four markers per wait, even if an older two-marker image is still available. Each pair needs a new directory. The paired collector uses temporary tracing privileges in WSL and launches QEMU as the specified non-root account. To override image selection, replace `sudo bash trace/oneshot-pair.sh` in both loops with `sudo env CUSTOM_KERNEL="/path/to/bzImage" bash trace/oneshot-pair.sh`.

```bash
lab=${LAB_DIR:-"$HOME/ubuntu-kernel-timers-lab"}
mkdir -p "$lab/trace"
TRACE_GUEST=oneshot GUEST_IMAGE="$lab/trace/guest-oneshot.cpio.gz" bash scripts/pack-guest.sh
gcc -O2 -Wall -Wextra -Werror -shared -fPIC trace/qemu-stamp.c -ldl -o "$lab/trace/qemu-stamp.so"
for pair in "01 default baseline" "02 default custom" "03 periodic baseline" \
            "04 default custom" "05 periodic custom" "06 default baseline" "07 plain custom"
do
    read -r id mode first <<< "$pair"
    sudo bash trace/oneshot-pair.sh "$(id -un)" "runs/repeat/$id" "$mode" "$first" || break
done
python3 -B timerlab.py oneshot runs/repeat --output runs/paired-report
```

The CLI writes tables to the new output directory. Low-level `trace/analyze-oneshot*.py` scripts regenerate tables in place. The optional static plot requires Matplotlib and can be built with `python3 -B trace/plot-oneshot.py runs/paired-report`. Run the offline one-shot tests with `python3 -B -m unittest discover -s tests -p "test_oneshot*.py" -v`.

### Supplemental controls

These commands use a separate directory for each run. The stock-only activity boot records guest events while using the same probe and second serial port. The native pairs use the original test binary and only the console port. `observe`, `awake` and `quiet` enable guest ftrace on stock. `awake` sets the disposable guest's serial runtime controls to `on` and `quiet` sends the console copy of TAP to `/dev/null`. All variants save TAP in the guest.

```bash
TRACE_GUEST=oneshot-activity GUEST_IMAGE="$lab/trace/guest-oneshot-activity.cpio.gz" bash scripts/pack-guest.sh
mkdir -p runs/repeat/activity
sudo -u "$(id -un)" -g kvm -- bash trace/oneshot-vm.sh baseline runs/repeat/activity activity
python3 -B trace/analyze-oneshot-activity.py runs/repeat/activity

TRACE_GUEST=oneshot-native GUEST_IMAGE="$lab/trace/guest-oneshot-native.cpio.gz" bash scripts/pack-guest.sh
for pair in "01 original custom" "02 observe baseline" "03 awake custom" "04 quiet baseline"
do
    read -r id mode first <<< "$pair"
    sudo bash trace/oneshot-pair.sh "$(id -un)" "runs/repeat/native/$id" "$mode" "$first" || break
done
python3 -B trace/analyze-oneshot-native.py runs/repeat/native
```

Run `python3 -B timerlab.py oneshot runs/repeat --output runs/with-controls` to include both supplemental studies. The native control analyzer checks the original kernel and QEMU hashes against `results/v1-comparison`. With different images, keep those controls outside the paired study directory.
