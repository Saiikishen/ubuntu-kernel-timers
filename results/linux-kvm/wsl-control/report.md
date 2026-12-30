# TimerLab 1.1.0.dev0 | Linux/KVM

**FAIL** across 2 guest boots. The host ran 6.6.87.2-microsoft-standard-WSL2 using tsc. Guest machine pc-i440fx-10.0, default idle ticks.

This is a WSL control. It cannot establish behaviour outside WSL.

## Observed delays

| Run | Probe failures | RAW corroborates failure | RAW agrees | Max excess | MONO ms per RAW s | Tick (us) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [01-oneshot-baseline](01-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 29.687 ms | 916.554 | 9166, 9167, 10000 |
| [01-oneshot-custom](01-oneshot-custom/timers.tap) | 9/12 | 0 | 3/12 | 90.241 ms | 925.402 | 9166, 9167, 9999, 10000, 10833 |

In round 01, 5/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

Each one-shot case fails at 40 ms or more. Each nsleep group averages ten sleeps and fails above 40 ms. Probe counts preserve the guest verdicts. Outer markers can establish a pass and inner markers can establish a failure. For nsleep, the relative loop has inner markers and absolute calls have outer markers. The rate is the median for one-second measurements.

**Check marker overhead.** The host interval disagreed with or could not resolve 9 guest verdicts. A single bound can leave the guest verdict unresolved.

## Failures and marker discrepancies

| Run | Clock | Mode | Request (ns) | Guest (ms) | Probe | RAW bounds (ms) | Host check | MONO ms per RAW s |
| --- | --- | --- | ---: | ---: | --- | ---: | --- | ---: |
| 01-oneshot-custom | CLOCK_REALTIME | ABSTIME | 1000000000 | 89.954445 | FAILED | ≤ 90.266422 | uncertain | 916.554 |
| 01-oneshot-custom | CLOCK_REALTIME | RELTIME | 1000000000 | 90.056068 | FAILED | ≤ 90.365220 | uncertain | 916.554 |
| 01-oneshot-custom | CLOCK_MONOTONIC | ABSTIME | 1000000000 | 90.014288 | FAILED | ≤ 90.292522 | uncertain | 916.554 |
| 01-oneshot-custom | CLOCK_MONOTONIC | RELTIME | 1000000000 | 64.594344 | FAILED | ≤ 64.864893 | uncertain | 938.565 |
| 01-oneshot-custom | CLOCK_BOOTTIME | ABSTIME | 1000000000 | 90.240802 | FAILED | ≤ 90.630667 | uncertain | 916.554 |
| 01-oneshot-custom | CLOCK_BOOTTIME | RELTIME | 1000000000 | 90.211220 | FAILED | ≤ 90.516174 | uncertain | 916.554 |
| 01-oneshot-custom | CLOCK_REALTIME_ALARM | ABSTIME | 1000000000 | 89.891756 | FAILED | ≤ 90.136014 | uncertain | 916.554 |
| 01-oneshot-custom | CLOCK_TAI | ABSTIME | 1000000000 | 51.411182 | FAILED | ≤ 51.633269 | uncertain | 950.740 |
| 01-oneshot-custom | CLOCK_TAI | RELTIME | 1000000000 | 69.575318 | FAILED | ≤ 69.881795 | uncertain | 934.250 |

## Comparison with recorded WSL runs

| Run | WSL failures | WSL rate | Same failed cases | Different inputs |
| --- | ---: | ---: | ---: | --- |
| 01-oneshot-baseline | 1/12 | 916.667 | 0 | None recorded |
| 01-oneshot-custom | 12/12 | 916.667 | 9 | None recorded |

Shared failures match clock, mode and duration. The WSL one-shot reference uses pair 07 for default ticks or 03 for periodic ticks. The WSL sleep control ran the stock guest alone. A second guest changes the load. Even matching binaries do not guarantee matching CPU features or scheduling.

RAW is a second interval measurement on the Linux host. Marker overhead, nested clocks and scheduling can affect it. This mode does not trace KVM deadlines or collect Windows receipts. A similar delay alone cannot identify its cause.

[Per-case evidence and capture identities](report.json)
