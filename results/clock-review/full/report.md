# TimerLab 1.1.0.dev0 | Linux/KVM

**PASS** across 6 guest boots. The host ran 6.6.87.2-microsoft-standard-WSL2 using tsc. Guest machine pc-i440fx-10.0, default idle ticks.

This is a WSL control. It cannot establish behaviour outside WSL.

**One-shot only.** The guest skipped periodic set-timer-lat cases. The idle tick setting is independent of this selection.

**CPU pinning.** The QEMU launchers requested `--pin-cpus 0,6:12,14` in launch order. Each mask covers the entire VM and leaves the host free to schedule other tasks there.
Paired guests use the first mask for baseline and the second for custom on odd rounds, then swap masks on even rounds. A solo guest always uses the first mask.

## Observed delays

| Run | Probe failures | RAW corroborates failure | RAW agrees | Max excess | MONO ms per RAW s | Tick (us) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [01-oneshot-baseline](01-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 1.488 ms | 1000.065 | 9995, 9997, 9999, 10001, 10002, 10003, 10004 |
| [01-oneshot-custom](01-oneshot-custom/timers.tap) | 0/12 | 0 | 12/12 | 2.163 ms | 1000.065 | 9995, 9997, 9999, 10000, 10001, 10002, 10003, 10004 |
| [02-oneshot-baseline](02-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 2.224 ms | 999.900 | 9999, 10000, 10001, 10003, 10007, 10028, 10029, 10030 |
| [02-oneshot-custom](02-oneshot-custom/timers.tap) | 0/12 | 0 | 12/12 | 3.447 ms | 999.895 | 9999, 10000, 10001, 10003, 10007, 10028, 10029, 10030 |
| [03-oneshot-baseline](03-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 1.247 ms | 1000.071 | 9988, 9994, 9997, 9998, 9999, 10001, 10002, 10003, 10004, 10005, 10006 |
| [03-oneshot-custom](03-oneshot-custom/timers.tap) | 0/12 | 0 | 12/12 | 1.320 ms | 1000.071 | 9988, 9994, 9997, 9998, 9999, 10001, 10002, 10003, 10004, 10005, 10006 |

In round 01, 12/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

In round 02, 12/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

In round 03, 12/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

Each one-shot case fails at 40 ms or more. Each nsleep group averages ten sleeps and fails above 40 ms. Probe counts preserve the guest verdicts. Outer markers can establish a pass and inner markers can establish a failure. For nsleep, the relative loop has inner markers and absolute calls have outer markers. The rate is the median for one-second measurements.

## Comparison with recorded WSL runs

| Run | WSL failures | WSL rate | Same failed cases | Different inputs |
| --- | ---: | ---: | ---: | --- |
| 01-oneshot-baseline | 1/12 | 916.667 | 0 | kernel_sha256, image_sha256, shim_sha256, settings, probe |
| 01-oneshot-custom | 12/12 | 916.667 | 0 | kernel_sha256, image_sha256, shim_sha256, settings, probe |
| 02-oneshot-baseline | 1/12 | 916.667 | 0 | kernel_sha256, image_sha256, shim_sha256, settings, probe |
| 02-oneshot-custom | 12/12 | 916.667 | 0 | kernel_sha256, image_sha256, shim_sha256, settings, probe |
| 03-oneshot-baseline | 1/12 | 916.667 | 0 | kernel_sha256, image_sha256, shim_sha256, settings, probe |
| 03-oneshot-custom | 12/12 | 916.667 | 0 | kernel_sha256, image_sha256, shim_sha256, settings, probe |

Shared failures match clock, mode and duration. The WSL one-shot reference uses pair 07 for default ticks or 03 for periodic ticks. The WSL sleep control ran the stock guest alone. A second guest changes the load. Even matching binaries do not guarantee matching CPU features or scheduling.

RAW is a second interval measurement on the Linux host. Marker overhead, nested clocks and scheduling can affect it. This mode does not trace KVM deadlines or collect Windows receipts. A similar delay alone cannot identify its cause.

[Per-case evidence and capture identities](report.json)

## Kernel regression check

**NO_REGRESSION** ([paired latency report](regression/report.md)). The primary timer verdict is independent of this comparison.
