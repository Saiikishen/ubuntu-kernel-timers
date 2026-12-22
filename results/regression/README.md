# TimerLab | Stock and custom kernel comparison

Ubuntu `6.8.0-155-generic` and `6.8.12-timerlab` ran in QEMU/KVM on WSL2. Each setting used three paired rounds and 12 one-second waits per kernel per round. The 12 guest boot IDs were distinct. The kernel hashes matched those in the archived nine-program comparison.

**The custom kernel missed five deadlines with default ticks. All five coincided with a slow host clock.** With periodic ticks enabled in the guests, none of the 72 waits missed the 40 ms limit. The [default](default/linux-host.json) and [periodic](periodic/linux-host.json) batches used different WSL2 host boots, so the change in measured outcomes cannot be attributed to the guest tick setting alone.

| Guest tick policy | Kernel | Missed | Median excess | Worst excess |
| --- | --- | ---: | ---: | ---: |
| Default | Stock | 0/36 | 0.799 ms | 31.089 ms |
| Default | Custom | 5/36 | 11.957 ms | 90.660 ms |
| Periodic | Stock | 0/36 | 0.223 ms | 0.446 ms |
| Periodic | Custom | 0/36 | 0.155 ms | 0.421 ms |

## What the detector decided

- **[Default ticks](default/regression/report.md) — INCONCLUSIVE.** The host RAW intervals agreed with every guest verdict. The custom guest's five late waits ran while host MONOTONIC advanced 915.944 to 959.010 ms per RAW second. Only 14 of the 36 matched pairs qualified. Four clock and mode combinations were unchanged and eight were inconclusive. [Boot reports and raw inputs](default/report.md)
- **[Periodic ticks](periodic/regression/report.md) — INCONCLUSIVE.** The timer test passed. Nine of the 36 pairs qualified for the regression check. Two combinations were unchanged and ten were inconclusive. [Boot reports and raw inputs](periodic/report.md)
- **[Archived program outcomes](suite/report.md) — NO_REGRESSION.** Seven of nine programs passed on each kernel. Both failed `nsleep-lat` and `set-timer-lat`. Inside the latter, 11 additional one-shot waits missed their deadline on custom. This comparison reuses the [v1.0.0 capture](../v1-comparison/README.md). The fresh boots above measured one-shot latency.

## How the measurements were collected

Both guests used two vCPUs, 1 GiB of RAM, the same QEMU binary and the same instrumented guest image. The launcher reversed their start order in round two. Each kernel ran six clocks in absolute and relative mode. The medians above pool the 36 observed excess times per kernel and setting. The detector compares individual waits within each round.

The [default](default/regression/report.json) and [periodic](periodic/regression/report.json) evidence files include each signed delay difference, both host rates and the reason for each exclusion. Each guest directory contains its TAP log, serial archive, host clock samples, marker timestamps and input hashes. Local launcher paths and empty sampler logs are omitted.

## Recheck the evidence

From the TimerLab checkout, these offline commands read the raw data and write new reports. The first two return 3 for inconclusive evidence. The third returns 0 for unchanged program outcomes.

```sh
python timerlab.py regress results/regression/default --fail-on-regression
python timerlab.py regress results/regression/periodic --fail-on-regression
python timerlab.py regress results/v1-comparison --fail-on-regression
```

To verify the saved verdicts and the files extracted from all 12 serial archives, run

```sh
python -B -m unittest discover -s tests -p test_regression_study.py -v
```

The [screening rules](../../USAGE.md#check-for-kernel-regressions) require repeated, overlapping measurements and consistent host clocks. These captures can establish which timers were late under WSL2. An independent host with a stable clock would help distinguish the kernel effect from host clock adjustment.
