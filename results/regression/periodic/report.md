# TimerLab 1.1.0.dev0 | Linux/KVM

**PASS** across 6 guest boots. The host ran 6.6.87.2-microsoft-standard-WSL2 using tsc. Guest machine pc-i440fx-10.0, periodic idle ticks.

This is a WSL control. It cannot establish behaviour outside WSL.

## Observed delays

| Run | Probe failures | RAW corroborates failure | RAW agrees | Max excess | MONO ms per RAW s | Tick (us) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [01-oneshot-baseline](01-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 0.253 ms | 990.495 | 9167, 9277, 9743, 9770, 9781, 9820, 9900, 9992, 10000 |
| [01-oneshot-custom](01-oneshot-custom/timers.tap) | 0/12 | 0 | 12/12 | 0.421 ms | 986.494 | 9277, 9417, 9743, 9770, 9781, 9820, 9900, 9992, 10000 |
| [02-oneshot-baseline](02-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 0.446 ms | 977.232 | 9314, 9489, 9544, 9714, 9746, 9762, 9783, 9786, 10000 |
| [02-oneshot-custom](02-oneshot-custom/timers.tap) | 0/12 | 0 | 12/12 | 0.298 ms | 977.232 | 9314, 9489, 9544, 9714, 9746, 9762, 9783, 9786, 10000 |
| [03-oneshot-baseline](03-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 0.387 ms | 977.040 | 9422, 9428, 9481, 9512, 9581, 9763, 9768, 9786, 9801, 10000 |
| [03-oneshot-custom](03-oneshot-custom/timers.tap) | 0/12 | 0 | 12/12 | 0.321 ms | 977.374 | 9422, 9428, 9481, 9512, 9581, 9763, 9768, 9786, 9801, 10000 |

In round 01, 12/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

In round 02, 12/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

In round 03, 12/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

Each one-shot case fails at 40 ms or more. Each nsleep group averages ten sleeps and fails above 40 ms. Probe counts preserve the guest verdicts. Outer markers can establish a pass and inner markers can establish a failure. For nsleep, the relative loop has inner markers and absolute calls have outer markers. The rate is the median for one-second measurements.

## Comparison with recorded WSL runs

| Run | WSL failures | WSL rate | Same failed cases | Different inputs |
| --- | ---: | ---: | ---: | --- |
| 01-oneshot-baseline | 0/12 | 916.667 | 0 | None recorded |
| 01-oneshot-custom | 0/12 | 916.667 | 0 | None recorded |
| 02-oneshot-baseline | 0/12 | 916.667 | 0 | None recorded |
| 02-oneshot-custom | 0/12 | 916.667 | 0 | None recorded |
| 03-oneshot-baseline | 0/12 | 916.667 | 0 | None recorded |
| 03-oneshot-custom | 0/12 | 916.667 | 0 | None recorded |

Shared failures match clock, mode and duration. The WSL one-shot reference uses pair 07 for default ticks or 03 for periodic ticks. The WSL sleep control ran the stock guest alone. A second guest changes the load. Even matching binaries do not guarantee matching CPU features or scheduling.

RAW is a second interval measurement on the Linux host. Marker overhead, nested clocks and scheduling can affect it. This mode does not trace KVM deadlines or collect Windows receipts. A similar delay alone cannot identify its cause.

[Per-case evidence and capture identities](report.json)

## Kernel regression check

**INCONCLUSIVE** ([paired latency report](regression/report.md)). The primary timer verdict is independent of this comparison.
