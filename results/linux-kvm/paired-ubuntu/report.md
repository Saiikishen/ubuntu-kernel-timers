# TimerLab 1.1.0.dev0 | Linux/KVM

**FAIL** across 2 guest boots. The host ran 6.8.0-155-generic using kvm-clock. Guest machine pc-i440fx-10.0, default idle ticks.

The Linux host itself ran inside WSL (6.6.87.2-microsoft-standard-WSL2). This nested comparison retains WSL underneath the Linux KVM host.

## Observed delays

| Run | Probe failures | RAW corroborates failure | RAW agrees | Max excess | MONO ms per RAW s | Tick (us) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [01-oneshot-baseline](01-oneshot-baseline/timers.tap) | 3/12 | 0 | 8/12 | 89.671 ms | 999.997 | 10000 |
| [01-oneshot-custom](01-oneshot-custom/timers.tap) | 0/12 | 0 | 11/12 | 38.087 ms | 1000.000 | 10000 |

In round 01, 0/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

Each one-shot case fails at 40 ms or more. Each nsleep group averages ten sleeps and fails above 40 ms. Probe counts preserve the guest verdicts. Outer markers can establish a pass and inner markers can establish a failure. For nsleep, the relative loop has inner markers and absolute calls have outer markers. The rate is the median for one-second measurements.

**Check marker overhead.** The host interval disagreed with or could not resolve 5 guest verdicts. A single bound can leave the guest verdict unresolved.

## Failures and marker discrepancies

| Run | Clock | Mode | Request (ns) | Guest (ms) | Probe | RAW bounds (ms) | Host check | MONO ms per RAW s |
| --- | --- | --- | ---: | ---: | --- | ---: | --- | ---: |
| 01-oneshot-baseline | CLOCK_BOOTTIME | ABSTIME | 1000000000 | 39.046291 | OK | ≤ 46.642137 | uncertain | 999.997 |
| 01-oneshot-baseline | CLOCK_REALTIME_ALARM | RELTIME | 1000000000 | 51.005521 | FAILED | ≤ 97.959366 | uncertain | 999.934 |
| 01-oneshot-baseline | CLOCK_BOOTTIME_ALARM | ABSTIME | 1000000000 | 46.003596 | FAILED | ≤ 60.617761 | uncertain | 1000.007 |
| 01-oneshot-baseline | CLOCK_BOOTTIME_ALARM | RELTIME | 1000000000 | 89.671006 | FAILED | ≤ 126.800823 | uncertain | 999.765 |
| 01-oneshot-custom | CLOCK_BOOTTIME_ALARM | ABSTIME | 1000000000 | 38.086847 | OK | ≤ 44.066660 | uncertain | 1000.000 |

## Comparison with recorded WSL runs

| Run | WSL failures | WSL rate | Same failed cases | Different inputs |
| --- | ---: | ---: | ---: | --- |
| 01-oneshot-baseline | 1/12 | 916.667 | 1 | None recorded |
| 01-oneshot-custom | 12/12 | 916.667 | 0 | None recorded |

Shared failures match clock, mode and duration. The WSL one-shot reference uses pair 07 for default ticks or 03 for periodic ticks. The WSL sleep control ran the stock guest alone. A second guest changes the load. Even matching binaries do not guarantee matching CPU features or scheduling.

RAW is a second interval measurement on the Linux host. Marker overhead, nested clocks and scheduling can affect it. This mode does not trace KVM deadlines or collect Windows receipts. A similar delay alone cannot identify its cause.

[Per-case evidence and capture identities](report.json)
