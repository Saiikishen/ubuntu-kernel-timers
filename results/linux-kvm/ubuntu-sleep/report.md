# TimerLab 1.1.0.dev0 | Linux/KVM

**INCONCLUSIVE** across 1 guest boot. The host ran 6.8.0-155-generic using kvm-clock. Guest machine pc-i440fx-10.0, default idle ticks.

The Linux host itself ran inside WSL (6.6.87.2-microsoft-standard-WSL2). This nested comparison retains WSL underneath the Linux KVM host.

## Observed delays

| Run | Probe failures | RAW corroborates failure | RAW agrees | Max excess | MONO ms per RAW s | Tick (us) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [01-nsleep-baseline](01-nsleep-baseline/timers.tap) | 1/59 | 0 | 28/59 | 40.197 ms | 1000.000 | 10000 |

**Serial export warning.** The reader removed interleaved guest diagnostics from 01-nsleep-baseline and verified the archive. [Review the recovery log](01-nsleep-baseline/archive-recovery.txt).

01-nsleep-baseline had 1/11 failed probe groups at one second. The table includes every measured duration. Instrumentation could explain 1 of those threshold crossings.

Each one-shot case fails at 40 ms or more. Each nsleep group averages ten sleeps and fails above 40 ms. Probe counts preserve the guest verdicts. Outer markers can establish a pass and inner markers can establish a failure. For nsleep, the relative loop has inner markers and absolute calls have outer markers. The rate is the median for one-second measurements.

**Check marker overhead.** The host interval disagreed with or could not resolve 31 guest verdicts. A single bound can leave the guest verdict unresolved.

## Failures and marker discrepancies

| Run | Clock | Mode | Request (ns) | Guest (ms) | Probe | RAW bounds (ms) | Host check | MONO ms per RAW s |
| --- | --- | --- | ---: | ---: | --- | ---: | --- | ---: |
| 01-nsleep-baseline | CLOCK_REALTIME | relative | 10 | 15.395480 | PASS | ≥ 15.013201 | uncertain | 1000.006 |
| 01-nsleep-baseline | CLOCK_REALTIME | relative | 1000 | 3.666915 | PASS | ≥ 3.571931 | uncertain | 999.562 |
| 01-nsleep-baseline | CLOCK_REALTIME | relative | 100000 | 16.221520 | PASS | ≥ 15.906560 | uncertain | 999.992 |
| 01-nsleep-baseline | CLOCK_REALTIME | relative | 10000000 | 20.291096 | PASS | ≥ 19.468759 | uncertain | 1000.018 |
| 01-nsleep-baseline | CLOCK_REALTIME | relative | 1000000000 | 29.141690 | PASS | ≥ 28.550744 | uncertain | 1000.000 |
| 01-nsleep-baseline | CLOCK_REALTIME | absolute | 1000000000 | 36.575468 | PASS | ≤ 41.133608 | uncertain | 1000.000 |
| 01-nsleep-baseline | CLOCK_MONOTONIC | relative | 10 | 8.183404 | PASS | ≥ 7.954889 | uncertain | 998.621 |
| 01-nsleep-baseline | CLOCK_MONOTONIC | relative | 1000 | 14.687487 | PASS | ≥ 13.531154 | uncertain | 1000.028 |
| 01-nsleep-baseline | CLOCK_MONOTONIC | relative | 100000 | 4.508465 | PASS | ≥ 4.368340 | uncertain | 999.904 |
| 01-nsleep-baseline | CLOCK_MONOTONIC | relative | 10000000 | 20.488171 | PASS | ≥ 19.670313 | uncertain | 1000.025 |
| 01-nsleep-baseline | CLOCK_MONOTONIC | relative | 1000000000 | 35.772729 | PASS | ≥ 34.567167 | uncertain | 1000.000 |
| 01-nsleep-baseline | CLOCK_BOOTTIME | relative | 10 | 28.245514 | PASS | ≥ 27.589523 | uncertain | 999.982 |
| 01-nsleep-baseline | CLOCK_BOOTTIME | relative | 1000 | 4.008311 | PASS | ≥ 3.908574 | uncertain | 1000.599 |
| 01-nsleep-baseline | CLOCK_BOOTTIME | relative | 100000 | 12.796491 | PASS | ≥ 12.557888 | uncertain | 999.986 |
| 01-nsleep-baseline | CLOCK_BOOTTIME | relative | 10000000 | 20.235641 | PASS | ≥ 20.001167 | uncertain | 999.998 |
| 01-nsleep-baseline | CLOCK_BOOTTIME | relative | 1000000000 | 25.275721 | PASS | ≥ 25.112355 | uncertain | 1000.000 |
| 01-nsleep-baseline | CLOCK_REALTIME_ALARM | relative | 10 | 16.643219 | PASS | ≥ 15.335202 | uncertain | 999.986 |
| 01-nsleep-baseline | CLOCK_REALTIME_ALARM | relative | 1000 | 14.794628 | PASS | ≥ 14.646767 | uncertain | 999.845 |
| 01-nsleep-baseline | CLOCK_REALTIME_ALARM | relative | 100000 | 3.606731 | PASS | ≥ 3.479233 | uncertain | 1000.506 |
| 01-nsleep-baseline | CLOCK_REALTIME_ALARM | relative | 10000000 | 18.346191 | PASS | ≥ 17.184078 | uncertain | 1000.225 |
| 01-nsleep-baseline | CLOCK_REALTIME_ALARM | relative | 1000000000 | 24.197638 | PASS | ≥ 24.084293 | uncertain | 1000.000 |
| 01-nsleep-baseline | CLOCK_BOOTTIME_ALARM | relative | 10 | 19.000007 | PASS | ≥ 17.087196 | uncertain | 1000.035 |
| 01-nsleep-baseline | CLOCK_BOOTTIME_ALARM | relative | 1000 | 18.104100 | PASS | ≥ 17.956980 | uncertain | 1000.004 |
| 01-nsleep-baseline | CLOCK_BOOTTIME_ALARM | relative | 100000 | 3.913420 | PASS | ≥ 3.818817 | uncertain | 1000.455 |
| 01-nsleep-baseline | CLOCK_BOOTTIME_ALARM | relative | 10000000 | 15.679858 | PASS | ≥ 15.300226 | uncertain | 1000.016 |
| 01-nsleep-baseline | CLOCK_BOOTTIME_ALARM | relative | 1000000000 | 40.197104 | FAIL | ≥ 40.055585 | uncertain | 1000.000 |
| 01-nsleep-baseline | CLOCK_TAI | relative | 10 | 3.805286 | PASS | ≥ 3.701351 | uncertain | 1000.020 |
| 01-nsleep-baseline | CLOCK_TAI | relative | 1000 | 5.724419 | PASS | ≥ 5.233244 | uncertain | 999.973 |
| 01-nsleep-baseline | CLOCK_TAI | relative | 100000 | 17.998124 | PASS | ≥ 17.742345 | uncertain | 1000.010 |
| 01-nsleep-baseline | CLOCK_TAI | relative | 10000000 | 7.563245 | PASS | ≥ 7.354049 | uncertain | 1000.486 |
| 01-nsleep-baseline | CLOCK_TAI | relative | 1000000000 | 26.882276 | PASS | ≥ 26.677791 | uncertain | 1000.005 |

### Inside the failed groups in 01-nsleep-baseline

The selftest uses the group mean. Inner reads surround individual calls. Relative groups also include time spent between calls.

| Clock | Mode | Request (ns) | Calls above 40 ms | Inner mean | Median | Slowest |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| CLOCK_BOOTTIME_ALARM | relative | 1000000000 | 2/10 | 34.084 ms | 36.916 ms | 45.565 ms |

**INCONCLUSIVE due to marker overhead.** For CLOCK_BOOTTIME_ALARM relative (1000000000 ns), the loop exceeded the inner mean by 6.113 ms per call. The two marker brackets averaged 6.069 ms per call. Subtracting them gives 34.128 ms of excess. QEMU's two port logfile writes averaged 0.132 ms combined. Guest brackets also span VM exits, emulation and scheduling. The capture cannot apportion those costs or predict a run without markers.

[Individual sleeps](01-nsleep-baseline/nsleep-clock-samples.tsv)

## Comparison with recorded WSL runs

| Run | WSL failures | WSL rate | Same failed cases | Different inputs |
| --- | ---: | ---: | ---: | --- |
| 01-nsleep-baseline | 6/55 | 916.667 | 1 | None recorded |

Shared failures match clock, mode and duration. The WSL one-shot reference uses pair 07 for default ticks or 03 for periodic ticks. The WSL sleep control ran the stock guest alone. A second guest changes the load. Even matching binaries do not guarantee matching CPU features or scheduling.

RAW is a second interval measurement on the Linux host. Marker overhead, nested clocks and scheduling can affect it. This mode does not trace KVM deadlines or collect Windows receipts. A similar delay alone cannot identify its cause.

[Per-case evidence and capture identities](report.json)
