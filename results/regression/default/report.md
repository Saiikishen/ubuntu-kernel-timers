# TimerLab 1.1.0.dev0 | Linux/KVM

**FAIL** across 6 guest boots. The host ran 6.6.87.2-microsoft-standard-WSL2 using tsc. Guest machine pc-i440fx-10.0, default idle ticks.

This is a WSL control. It cannot establish behaviour outside WSL.

## Observed delays

| Run | Probe failures | RAW corroborates failure | RAW agrees | Max excess | MONO ms per RAW s | Tick (us) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [01-oneshot-baseline](01-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 24.043 ms | 996.302 | 9359, 9758, 9773, 9805, 9891, 9986, 9992, 9994, 9997, 9999, 10000 |
| [01-oneshot-custom](01-oneshot-custom/timers.tap) | 1/12 | 0 | 11/12 | 67.794 ms | 998.929 | 9359, 9758, 9773, 9805, 9891, 9986, 9992, 9994, 9997, 9999, 10000 |
| [02-oneshot-baseline](02-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 16.492 ms | 990.120 | 9159, 9664, 9733, 9781, 9791, 9846, 9861, 9876, 9970, 9992 |
| [02-oneshot-custom](02-oneshot-custom/timers.tap) | 1/12 | 0 | 11/12 | 41.855 ms | 986.707 | 9159, 9664, 9733, 9781, 9791, 9846, 9861, 9876, 9970, 9992 |
| [03-oneshot-baseline](03-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 31.089 ms | 986.570 | 9159, 9235, 9401, 9523, 9711, 9845, 9858, 9992 |
| [03-oneshot-custom](03-oneshot-custom/timers.tap) | 3/12 | 0 | 9/12 | 90.660 ms | 985.122 | 9159, 9235, 9401, 9523, 9587, 9711, 9845, 9858, 9992 |

In round 01, 12/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

In round 02, 12/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

In round 03, 12/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

Each one-shot case fails at 40 ms or more. Each nsleep group averages ten sleeps and fails above 40 ms. Probe counts preserve the guest verdicts. Outer markers can establish a pass and inner markers can establish a failure. For nsleep, the relative loop has inner markers and absolute calls have outer markers. The rate is the median for one-second measurements.

**Check marker overhead.** The host interval disagreed with or could not resolve 5 guest verdicts. A single bound can leave the guest verdict unresolved.

## Failures and marker discrepancies

| Run | Clock | Mode | Request (ns) | Guest (ms) | Probe | RAW bounds (ms) | Host check | MONO ms per RAW s |
| --- | --- | --- | ---: | ---: | --- | ---: | --- | ---: |
| 01-oneshot-custom | CLOCK_REALTIME_ALARM | ABSTIME | 1000000000 | 67.793749 | FAILED | ≤ 68.043528 | uncertain | 935.878 |
| 02-oneshot-custom | CLOCK_REALTIME | ABSTIME | 1000000000 | 41.854758 | FAILED | ≤ 42.199708 | uncertain | 959.010 |
| 03-oneshot-custom | CLOCK_REALTIME | ABSTIME | 1000000000 | 49.618784 | FAILED | ≤ 49.913189 | uncertain | 952.308 |
| 03-oneshot-custom | CLOCK_REALTIME_ALARM | RELTIME | 1000000000 | 90.659536 | FAILED | ≤ 90.952486 | uncertain | 915.944 |
| 03-oneshot-custom | CLOCK_TAI | RELTIME | 1000000000 | 78.382237 | FAILED | ≤ 78.748367 | uncertain | 927.587 |

## Comparison with recorded WSL runs

| Run | WSL failures | WSL rate | Same failed cases | Different inputs |
| --- | ---: | ---: | ---: | --- |
| 01-oneshot-baseline | 1/12 | 916.667 | 0 | None recorded |
| 01-oneshot-custom | 12/12 | 916.667 | 1 | None recorded |
| 02-oneshot-baseline | 1/12 | 916.667 | 0 | None recorded |
| 02-oneshot-custom | 12/12 | 916.667 | 1 | None recorded |
| 03-oneshot-baseline | 1/12 | 916.667 | 0 | None recorded |
| 03-oneshot-custom | 12/12 | 916.667 | 3 | None recorded |

Shared failures match clock, mode and duration. The WSL one-shot reference uses pair 07 for default ticks or 03 for periodic ticks. The WSL sleep control ran the stock guest alone. A second guest changes the load. Even matching binaries do not guarantee matching CPU features or scheduling.

RAW is a second interval measurement on the Linux host. Marker overhead, nested clocks and scheduling can affect it. This mode does not trace KVM deadlines or collect Windows receipts. A similar delay alone cannot identify its cause.

[Per-case evidence and capture identities](report.json)

## Kernel regression check

**INCONCLUSIVE** ([paired latency report](regression/report.md)). The primary timer verdict is independent of this comparison.
