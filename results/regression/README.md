# TimerLab | Stock and custom kernel comparison

Ubuntu `6.8.0-155-generic` and `6.8.12-timerlab` ran in QEMU/KVM on WSL2. Each setting used three paired rounds and 12 one-second waits per kernel per round. The 12 guest boot IDs were distinct. The kernel hashes matched those in the archived nine-program comparison.

**The custom guest reported five late waits with default ticks. All five coincided with a slow host clock.** With periodic ticks enabled in the guests, all 72 waits passed the 40 ms test. The [default](default/linux-host.json) and [periodic](periodic/linux-host.json) batches used different WSL2 host boots. These observations cannot isolate the effect of changing the guest tick setting.

These reports reanalyse the original recordings. The table lists guest measurements. The original probe marked only the outside of each interval. A short outer interval confirms a pass, but a long one can include time when the vCPU was descheduled outside the guest clock reads. Without inner markers, these recordings cannot independently confirm a miss or bound the difference between the two waits.

| Guest tick policy | Kernel | Missed | Median excess | Worst excess |
| --- | --- | ---: | ---: | ---: |
| Default | Stock | 0/36 | 0.799 ms | 31.089 ms |
| Default | Custom | 5/36 | 11.957 ms | 90.660 ms |
| Periodic | Stock | 0/36 | 0.223 ms | 0.446 ms |
| Periodic | Custom | 0/36 | 0.155 ms | 0.421 ms |

## What the detector decided

- **[Default ticks](default/regression/report.md) returned INCONCLUSIVE.** All 67 guest passes have supporting RAW upper bounds. The host MONOTONIC clock advanced 915.944 to 959.010 ms per RAW second during the five reported misses. None of the 36 pairs had inner markers, and 23 also exceeded the host rate tolerance. [Boot reports and raw inputs](default/report.md)
- **[Periodic ticks](periodic/regression/report.md) returned INCONCLUSIVE.** All 72 guest passes have supporting RAW upper bounds. None of the 36 pairs had inner markers, and 28 also exceeded the host rate tolerance. [Boot reports and raw inputs](periodic/report.md)
- **[Archived program outcomes](suite/report.md) returned INCONCLUSIVE.** The [v1.0.0 capture](../v1-comparison/README.md) has seven passes and two failures on each kernel. Both failed `nsleep-lat` and `set-timer-lat`. The latter went from one to twelve late one-shot waits. The eleven new misses prevent a clean result even though all nine top-level outcomes match. One paired boot cannot establish a repeatable regression.

## How the measurements were collected

Both guests used two vCPUs, 1 GiB of RAM, the same QEMU binary and the same instrumented guest image. The launcher reversed their start order in round two. The records do not establish CPU pinning or exclude contention between guests. Each kernel ran six clocks in absolute and relative mode. The medians above pool the 36 observed excess times per kernel and setting. The detector compares individual waits within each round.

The [default](default/regression/report.json) and [periodic](periodic/regression/report.json) evidence files include each signed delay difference, both host rates and the reason for each exclusion. Each guest directory contains its TAP log, serial archive, host clock samples, marker timestamps and input hashes. Local launcher paths and empty sampler logs are omitted.

## Recheck the evidence

From the TimerLab checkout, these offline commands read the raw data and write new reports. All three return 3 for inconclusive evidence.

```sh
python timerlab.py regress results/regression/default --fail-on-regression
python timerlab.py regress results/regression/periodic --fail-on-regression
python timerlab.py regress results/v1-comparison --fail-on-regression
```

To verify the saved verdicts and the files extracted from all 12 serial archives, run

```sh
python -B -m unittest discover -s tests -p test_regression_study.py -v
```

The [screening rules](../../USAGE.md#check-for-kernel-regressions) require repeated, overlapping measurements and consistent host clocks. With the default 2 ms threshold, the host clock tolerance is 1 ms per RAW second. Repeat the comparison with inner and outer markers on a stable host. To isolate a kernel configuration change, build both guests from the same source revision and vary one setting at a time.
