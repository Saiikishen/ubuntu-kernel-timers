# TimerLab 1.1.0.dev0 | Linux/KVM

**FAIL** across 2 guest boots. The host ran 6.8.0-155-generic using kvm-clock. Guest machine pc-i440fx-10.0, default idle ticks.

The Linux host itself ran inside WSL (6.6.87.2-microsoft-standard-WSL2). This nested comparison retains WSL underneath the Linux KVM host.

## Observed delays

| Run | Failed | Failures also late on RAW | RAW agrees | Max excess | MONO ms per RAW s | Tick (us) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [01-oneshot-baseline](01-oneshot-baseline/timers.tap) | 3/12 | 3 | 11/12 | 89.671 ms | 999.997 | 10000 |
| [01-oneshot-custom](01-oneshot-custom/timers.tap) | 0/12 | 0 | 11/12 | 38.087 ms | 1000.000 | 10000 |

In round 01, 0/12 matched one-shot clock and mode intervals overlapped in host RAW time. Concurrent starts do not guarantee simultaneous measurements.

Each one-shot case fails at 40 ms or more. Each nsleep group averages ten sleeps and fails above 40 ms. RAW confirmation counts failures whose entire host marker interval meets the corresponding failure criterion. The rate is the median for one-second measurements.

**Check marker overhead.** The host interval disagreed with or could not resolve 2 guest verdicts. The markers cover more than the guest's timed region. The guest selftest determines the verdict.

## Failures and marker discrepancies

| Run | Clock | Mode | Request (ns) | Guest (ms) | Verdict | RAW bounds (ms) | Host check | MONO ms per RAW s |
| --- | --- | --- | ---: | ---: | --- | ---: | --- | ---: |
| 01-oneshot-baseline | CLOCK_BOOTTIME | ABSTIME | 1000000000 | 39.046291 | OK | 46.599127 to 46.642137 | conflict | 999.997 |
| 01-oneshot-baseline | CLOCK_REALTIME_ALARM | RELTIME | 1000000000 | 51.005521 | FAILED | 97.915091 to 97.959366 | corroborated | 999.934 |
| 01-oneshot-baseline | CLOCK_BOOTTIME_ALARM | ABSTIME | 1000000000 | 46.003596 | FAILED | 60.530215 to 60.617761 | corroborated | 1000.007 |
| 01-oneshot-baseline | CLOCK_BOOTTIME_ALARM | RELTIME | 1000000000 | 89.671006 | FAILED | 126.776466 to 126.800823 | corroborated | 999.765 |
| 01-oneshot-custom | CLOCK_BOOTTIME_ALARM | ABSTIME | 1000000000 | 38.086847 | OK | 43.726242 to 44.066660 | conflict | 1000.000 |

## Comparison with recorded WSL runs

| Run | WSL failures | WSL rate | Same failed cases | Different inputs |
| --- | ---: | ---: | ---: | --- |
| 01-oneshot-baseline | 1/12 | 916.667 | 1 | None recorded |
| 01-oneshot-custom | 12/12 | 916.667 | 0 | None recorded |

Shared failures match clock, mode and duration. The WSL one-shot reference uses pair 07 for default ticks or 03 for periodic ticks. The WSL sleep control ran the stock guest alone. A second guest changes the load. Even matching binaries do not guarantee matching CPU features or scheduling.

RAW is a second interval measurement on the Linux host. Marker overhead, nested clocks and scheduling can affect it. This mode does not trace KVM deadlines or collect Windows receipts. A similar delay alone cannot identify its cause.

[Per-case evidence and capture identities](report.json)
