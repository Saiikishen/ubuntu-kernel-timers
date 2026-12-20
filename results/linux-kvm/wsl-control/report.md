# TimerLab 1.1.0.dev0 | Linux/KVM

**FAIL** across 2 guest boots. The host ran 6.6.87.2-microsoft-standard-WSL2 using tsc. Guest machine pc-i440fx-10.0, default idle ticks.

This is a WSL control. It cannot establish behaviour outside WSL.

## Observed delays

| Run | Failed | Failures also late on RAW | RAW agrees | Max excess | MONO ms per RAW s | Tick (us) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [01-oneshot-baseline](01-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 29.687 ms | 916.554 | 9166, 9167, 10000 |
| [01-oneshot-custom](01-oneshot-custom/timers.tap) | 9/12 | 9 | 12/12 | 90.241 ms | 925.402 | 9166, 9167, 9999, 10000, 10833 |

In round 01, 5/12 matched one-shot clock and mode intervals overlapped in host RAW time. Concurrent starts do not guarantee simultaneous measurements.

Each one-shot case fails at 40 ms or more. Each nsleep group averages ten sleeps and fails above 40 ms. RAW confirmation counts failures whose entire host marker interval meets the corresponding failure criterion. The rate is the median for one-second measurements.

## Failures and marker discrepancies

| Run | Clock | Mode | Request (ns) | Guest (ms) | Verdict | RAW bounds (ms) | Host check | MONO ms per RAW s |
| --- | --- | --- | ---: | ---: | --- | ---: | --- | ---: |
| 01-oneshot-custom | CLOCK_REALTIME | ABSTIME | 1000000000 | 89.954445 | FAILED | 90.196359 to 90.266422 | corroborated | 916.554 |
| 01-oneshot-custom | CLOCK_REALTIME | RELTIME | 1000000000 | 90.056068 | FAILED | 90.315486 to 90.365220 | corroborated | 916.554 |
| 01-oneshot-custom | CLOCK_MONOTONIC | ABSTIME | 1000000000 | 90.014288 | FAILED | 90.223030 to 90.292522 | corroborated | 916.554 |
| 01-oneshot-custom | CLOCK_MONOTONIC | RELTIME | 1000000000 | 64.594344 | FAILED | 64.783248 to 64.864893 | corroborated | 938.565 |
| 01-oneshot-custom | CLOCK_BOOTTIME | ABSTIME | 1000000000 | 90.240802 | FAILED | 90.572867 to 90.630667 | corroborated | 916.554 |
| 01-oneshot-custom | CLOCK_BOOTTIME | RELTIME | 1000000000 | 90.211220 | FAILED | 90.466560 to 90.516174 | corroborated | 916.554 |
| 01-oneshot-custom | CLOCK_REALTIME_ALARM | ABSTIME | 1000000000 | 89.891756 | FAILED | 90.084075 to 90.136014 | corroborated | 916.554 |
| 01-oneshot-custom | CLOCK_TAI | ABSTIME | 1000000000 | 51.411182 | FAILED | 51.577504 to 51.633269 | corroborated | 950.740 |
| 01-oneshot-custom | CLOCK_TAI | RELTIME | 1000000000 | 69.575318 | FAILED | 69.793536 to 69.881795 | corroborated | 934.250 |

## Comparison with recorded WSL runs

| Run | WSL failures | WSL rate | Same failed cases | Different inputs |
| --- | ---: | ---: | ---: | --- |
| 01-oneshot-baseline | 1/12 | 916.667 | 0 | None recorded |
| 01-oneshot-custom | 12/12 | 916.667 | 9 | None recorded |

Shared failures match clock, mode and duration. The WSL one-shot reference uses pair 07 for default ticks or 03 for periodic ticks. The WSL sleep control ran the stock guest alone. A second guest changes the load. Even matching binaries do not guarantee matching CPU features or scheduling.

RAW is a second interval measurement on the Linux host. Marker overhead, nested clocks and scheduling can affect it. This mode does not trace KVM deadlines or collect Windows receipts. A similar delay alone cannot identify its cause.

[Per-case evidence and capture identities](report.json)
