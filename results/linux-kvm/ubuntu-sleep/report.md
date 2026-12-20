# TimerLab 1.1.0.dev0 | Linux/KVM

**FAIL** across 1 guest boot. The host ran 6.8.0-155-generic using kvm-clock. Guest machine pc-i440fx-10.0, default idle ticks.

The Linux host itself ran inside WSL (6.6.87.2-microsoft-standard-WSL2). This nested comparison retains WSL underneath the Linux KVM host.

## Observed delays

| Run | Failed | Failures also late on RAW | RAW agrees | Max excess | MONO ms per RAW s | Tick (us) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [01-nsleep-baseline](01-nsleep-baseline/timers.tap) | 1/59 | 1 | 58/59 | 40.197 ms | 1000.000 | 10000 |

**Serial export warning.** The reader removed interleaved guest diagnostics from 01-nsleep-baseline and verified the archive. [Review the recovery log](01-nsleep-baseline/archive-recovery.txt).

01-nsleep-baseline had 1/11 failed groups at one second. The table includes every measured duration.

Each one-shot case fails at 40 ms or more. Each nsleep group averages ten sleeps and fails above 40 ms. RAW confirmation counts failures whose entire host marker interval meets the corresponding failure criterion. The rate is the median for one-second measurements.

**Check marker overhead.** The host interval disagreed with or could not resolve 1 guest verdict. The markers cover more than the guest's timed region. The guest selftest determines the verdict.

## Failures and marker discrepancies

| Run | Clock | Mode | Request (ns) | Guest (ms) | Verdict | RAW bounds (ms) | Host check | MONO ms per RAW s |
| --- | --- | --- | ---: | ---: | --- | ---: | --- | ---: |
| 01-nsleep-baseline | CLOCK_REALTIME | absolute | 1000000000 | 36.575468 | PASS | 40.987344 to 41.133608 | conflict | 1000.000 |
| 01-nsleep-baseline | CLOCK_BOOTTIME_ALARM | relative | 1000000000 | 40.197104 | FAIL | 40.055585 to 40.059504 | corroborated | 1000.000 |

### Inside the failed groups in 01-nsleep-baseline

The selftest uses the group mean. Inner reads surround individual calls. Relative groups also include time spent between calls.

| Clock | Mode | Request (ns) | Calls above 40 ms | Inner mean | Median | Slowest |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| CLOCK_BOOTTIME_ALARM | relative | 1000000000 | 2/10 | 34.084 ms | 36.916 ms | 45.565 ms |

**Sensitive to marker overhead.** For CLOCK_BOOTTIME_ALARM relative (1000000000 ns), the loop exceeded the inner mean by 6.113 ms per call. The two marker brackets accounted for 6.069 ms per call, enough to cross the limit. Those brackets include scheduling delays. An uninstrumented run is needed to check the effect of removing them.

[Individual sleeps](01-nsleep-baseline/nsleep-clock-samples.tsv)

## Comparison with recorded WSL runs

| Run | WSL failures | WSL rate | Same failed cases | Different inputs |
| --- | ---: | ---: | ---: | --- |
| 01-nsleep-baseline | 6/55 | 916.667 | 1 | None recorded |

Shared failures match clock, mode and duration. The WSL one-shot reference uses pair 07 for default ticks or 03 for periodic ticks. The WSL sleep control ran the stock guest alone. A second guest changes the load. Even matching binaries do not guarantee matching CPU features or scheduling.

RAW is a second interval measurement on the Linux host. Marker overhead, nested clocks and scheduling can affect it. This mode does not trace KVM deadlines or collect Windows receipts. A similar delay alone cannot identify its cause.

[Per-case evidence and capture identities](report.json)
