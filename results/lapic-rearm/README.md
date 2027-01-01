# Why the custom guest was more sensitive to a slow WSL clock

**Stock usually had other timer events to service before it programmed a deadline near the end of the one-second wait.** On the custom guest, the local APIC often started that countdown about 14 ms into the wait. This left almost a full second exposed to the slow host clock. Repeatedly writing roughly the same target helped stock in some waits, but the projected outcome was already a pass before those rewrites.

[Interactive event viewer](index.html) · [One row per wait](tables/cases.tsv) · [Individual writes and expirations](tables/arms.tsv) · [Matched clocks and Windows samples](tables/matched.tsv) · [Summary](tables/summary.json)

Open `index.html` locally. Select a pair and expand the writes to see when KVM started, replaced or expired each countdown on the vCPU associated with the final interrupt. An unresolved wait has no inferred chain.

## Two separate experiments

| Evidence | Earlier severe WSL slowdown | Fresh WSL run |
| --- | --- | --- |
| Input | [Archived one-shot pairs](../oneshot/README.md) 01, 02, 04, 06 | [Three new paired boots](capture/), alternating VM launch order and CPU masks |
| Guest misses out of all waits | Stock 0/48, custom 47/48 | Stock 0/36, custom 0/36 |
| Complete candidate chains | Stock 42/48, custom 48/48 | Stock 15/36, custom 30/36 |
| Matched clock and mode with both chains available | 42 pairs, 20 with overlapping outer marker windows | 15 pairs, all with overlapping inner windows |
| First observed near-target write after the start marker, median | Stock 663.688 ms, custom 13.800 ms | Stock 626.676 ms, custom 13.751 ms |
| Final programmed countdown, median | Stock 317.441 ms, custom 986.120 ms | Stock 104.175 ms, custom 985.169 ms |

The medians use each guest's linked waits. In all 42 historical matches and all 15 fresh matches, custom first programmed a near-final target earlier and left a longer last countdown. In the fresh matches, custom reported a larger delay in 13 of 15. These are repeated observations on one laptop. Unmatched waits are excluded from the chain comparisons and retained in the case table.

The two studies share the stock Ubuntu and QEMU hashes. The earlier minimal kernel starts with SHA-256 `07085e60`, while the fresh one starts with `8ab45547`. Both report `6.8.12-timerlab`. The [original configuration](../custom/kernel.config) and [standalone builder configuration](https://github.com/Saiikishen/ubuntu-kernel-build/blob/dbea6aaa3394ba24eb9d7804d199e42c6b51179c/results/kernel.config) have the same SHA-256, `55411590d24985cc8d58a2f6e3d5f8225a6526e8780adcb374b100670bdd8e92`. The guest probe, initramfs, marker shim, warmup workload and host boot also changed. Compare the two studies separately.

## What changed during the severe slowdown

| Median per linked wait | Stock | Custom |
| --- | ---: | ---: |
| Verified nonzero TSC-deadline writes through final arm | 15 | 5 |
| Earlier arm expired, then a local IRQ and a new write | 9 | 3 |
| Active countdown replaced before expiry | 5 | 1 |
| Estimated extra time from the final countdown's clock rate | 28.859 ms | 89.574 ms |
| Guest-reported excess delay | 29.104 ms | 89.877 ms |
| KVM callback lateness relative to its adjusted deadline | 7.575 µs | 8.487 µs |

During the final countdown, **38 stock and 42 custom waits** had stable surrounding samples with a 9,167 µs tick. At 916.667 adjusted ms per raw second the expected extra time is approximately `countdown × (1/0.916667 − 1)`. A 440 ms uninterrupted countdown therefore adds roughly 40 ms on its own. This is an illustrative cutoff assuming no other errors. The stock countdowns spanned 32.819–393.446 ms and all passed. The custom countdowns spanned 983.941–991.492 ms and all failed in the guest. The host callback generally ran close to its adjusted deadline, even though the guest saw a late signal.

### Did repeated writes to the same target save stock?

The distinction is visible in [pair 01](../oneshot/01), CLOCK_REALTIME relative, wait 02. Both waits sampled a 9,167 µs tick.

| Event relative to each start marker | Stock | Custom |
| --- | ---: | ---: |
| First near-final write | 653.658 ms | 15.500 ms |
| Last near-final write | 830.573 ms | 15.500 ms |
| Projected excess if the first near-final countdown completed | 31.593 ms | 89.395 ms |
| Projected excess from the last countdown | 15.509 ms | 89.395 ms |
| Guest-reported excess | 15.782 ms | 89.806 ms |

In this example the later writes advanced stock's projected expiration by 16.084 ms. Its first near-final projection was already below the 40 ms limit. Across the historical chains, stock wrote a near-final target more than once in 41/42 waits. The median projected advance among those 41 was only **0.108 ms**. Fourteen advances exceeded 1 ms. Custom repeated the near-final target in 0/48. **Zero projected misses became passes through these rewrites.** The main difference was how late in the wait stock first selected that target. The traces cannot identify which guest kernel timer caused each intervening wake.

### What the new Windows measurement adds

The severe slowdown did not recur during the six fresh boots. WSL did slow measurably. In [fresh pair 01](capture/01), CLOCK_BOOTTIME relative, wait 06, both guests sampled a tick of 9,880 µs. The measured inner windows overlapped by 635 ms. [Windows QPC samples](capture/qpc.tsv) 124–128 surround both waits. Over about 2.033 seconds the adjusted Linux clock advanced **990.213–990.606 ms per Windows second**, while Linux RAW advanced **999.806–1000.206 ms**. These brackets compare clock rates. They do not timestamp individual guest signals.

| Live wait 06 | Stock | Custom |
| --- | ---: | ---: |
| Writes, including the final arm | 20 | 5 |
| Last countdown | 39.524 ms | 984.869 ms |
| Estimated clock stretch | 0.390 ms | 9.478 ms |
| Guest excess delay | 0.992 ms | 10.648 ms |
| Host RAW interval for excess | 0.843–1.139 ms | 10.056–10.817 ms |

The measured excess differed by 9.656 ms. Estimated stretch differed by 9.087 ms. Both guests passed. All 72 fresh verdicts were supported by inner and outer host markers. In the severe archive only outer markers exist. Those establish passes, but the 47 guest misses still lack independent lower bounds. The [separate four-marker slowdown study](../clock-review/README.md) observed real misses on another boot without these LAPIC event traces.

## How the trace is interpreted

1. Use host RAW time, both vCPU thread IDs, trace boundaries, COM2 marker order, and per-CPU loss counters. The guest clocksource is kvm-clock and both clock event devices are lapic-deadline. The start reference is the beginning of QEMU's S marker write. Fresh event selection starts after the inner s write and stops at the first handler marker e. Older captures have only S and E.
2. Require a unique local timer interrupt injection (vector 0xec) within 2 ms before the first handler marker across the entire VM. Require one qualifying software LAPIC expiration on that vCPU in the preceding 2 ms. The UART servicing vCPU may differ. The host identifies candidates, not the guest's POSIX timer object.
3. Follow that vCPU's writes through the selected final arm. Accept an ABS|HARD hrtimer start, software timer state and nonzero IA32_TSC_DEADLINE write (MSR 0x6e0) in order within 100 µs, with a stable timer token. Distinguish an expiration followed by an IRQ from a replacement before expiry. Reject missing writes, mode changes and ambiguous transitions. See the [analyzer](../../trace/analyze-rearms.py) and the status column of the case table.
4. Project each relevant host MONOTONIC deadline into RAW time by interpolation between surrounding samples. Estimated stretch is the projected RAW countdown minus its programmed MONOTONIC length. The projection uses the recorded clock path. It cannot predict how a changed workload would have affected the host. The nominal countdown also includes small timestamp and interpolation errors.
5. Define near-final writes as within 10,000 TSC ticks of the final MSR value **and** within 5 µs of its nominal target calculated from the arm time plus countdown. This is a proximity test. Multiple guest timers can have similar deadlines. A separate check selecting the first nominal target within 2 ms of S plus one second produced the same four group medians. One archived stock case (04/10) had a final nominal target 7.64 ms early. Excluding it changes stock's median first near-final write to 662.858 ms and final countdown to 317.467 ms.

Six historical stock waits had two nearby interrupt injections and were excluded. Of the 27 unlinked fresh waits, 24 lacked a unique IRQ or arm, two had a mode change or unmatched write, and one had an ambiguous transition. Different match rates can bias the comparison. No change to time services, host clock settings or kernel configuration was made for this run.

## Replay or collect

From the TimerLab checkout, rebuild into a new directory. The explicit flag acknowledges the distinct minimal kernel hashes. The analyzer enforces identical inputs within each batch and keeps the outputs separate.

```sh
python -B trace/analyze-rearms.py --live results/lapic-rearm/capture --archive results/oneshot --separate-builds --out runs/rearm-replay
python -B trace/rearm-view.py runs/rearm-replay runs/rearm-replay/index.html
python -B -m unittest discover -s tests -p test_lapic_rearm.py
```

For new captures use the [four-marker probe preparation](../../ONE-SHOT.md#capture-new-pairs) and a WSL2 Linux host with KVM trace events, private tracefs instances and accessible KVM module sections. Select two non-overlapping CPU masks allowed by the host. QEMU runs as the ordinary account. The collector has temporary tracing privileges. The new launcher reproduces the settings used for this study. It does not induce a clock slowdown.

```bash
mkdir -p runs/rearm-new
# Optional in a separate Windows terminal before starting the guests
# python -B experiments/clock-review/qpc.py runs/rearm-new/qpc.tsv --samples 585
for spec in '01 baseline' '02 custom' '03 baseline'; do
    read -r n first <<< "$spec"
    sudo env LAB_DIR="$HOME/ubuntu-kernel-timers-lab" CUSTOM_KERNEL="$HOME/ubuntu-kernel-build-output/bzImage" \
        bash trace/rearm-pair.sh "$(id -un)" "runs/rearm-new/$n" "$first" 2,4 8,10 || break
done
# After the optional Windows observer finishes
python3 -B trace/analyze-rearms.py --live runs/rearm-new --out runs/rearm-new-report
python3 -B trace/rearm-view.py runs/rearm-new-report runs/rearm-new-report/index.html
```

The paired processes used disjoint Linux CPU sets, swapped in round two. They share the physical machine and remain subject to Windows scheduling. A stronger causal test would trace guest timer queue changes on both kernels under the same sustained slowdown, then vary one source of guest wakeups at a time.
