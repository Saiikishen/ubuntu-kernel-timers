# TimerLab 1.1.0.dev0 | Linux/KVM

**FAIL** across 6 guest boots. The host ran 6.6.87.2-microsoft-standard-WSL2 using tsc. Guest machine pc-i440fx-10.0, default idle ticks.

This is a WSL control. It cannot establish behaviour outside WSL.

**One-shot only.** The guest skipped periodic set-timer-lat cases. The idle tick setting is independent of this selection.

**CPU pinning.** The QEMU launchers requested `--pin-cpus 2,4:8,10` in launch order. Each mask covers the entire VM and leaves the host free to schedule other tasks there.
Paired guests use the first mask for baseline and the second for custom on odd rounds, then swap masks on even rounds. A solo guest always uses the first mask.

## Observed delays

| Run | Probe failures | RAW corroborates failure | RAW agrees | Max excess | MONO ms per RAW s | Tick (us) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [01-oneshot-baseline](01-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 32.709 ms | 916.667 | 9167, 9187, 9588, 9617, 10000 |
| [01-oneshot-custom](01-oneshot-custom/timers.tap) | 10/12 | 10 | 12/12 | 90.730 ms | 917.669 | 9167, 9187, 9588, 9617, 10000 |
| [02-oneshot-baseline](02-oneshot-baseline/timers.tap) | 1/12 | 1 | 12/12 | 40.682 ms | 916.668 | 9167, 9269, 10000 |
| [02-oneshot-custom](02-oneshot-custom/timers.tap) | 10/12 | 10 | 12/12 | 90.369 ms | 916.667 | 9167, 9269, 10000 |
| [03-oneshot-baseline](03-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 34.425 ms | 916.667 | 9167, 9453, 10000 |
| [03-oneshot-custom](03-oneshot-custom/timers.tap) | 11/12 | 11 | 12/12 | 91.180 ms | 916.667 | 9167, 9453, 10000 |

In round 01, 9/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

In round 02, 7/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

In round 03, 12/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

Each one-shot case fails at 40 ms or more. Each nsleep group averages ten sleeps and fails above 40 ms. Probe counts preserve the guest verdicts. Outer markers can establish a pass and inner markers can establish a failure. For nsleep, the relative loop has inner markers and absolute calls have outer markers. The rate is the median for one-second measurements.

## Failures and marker discrepancies

| Run | Clock | Mode | Request (ns) | Guest (ms) | Probe | RAW bounds (ms) | Host check | MONO ms per RAW s |
| --- | --- | --- | ---: | ---: | --- | ---: | --- | ---: |
| 01-oneshot-custom | CLOCK_REALTIME | ABSTIME | 1000000000 | 86.489731 | FAILED | 86.294333 to 86.641393 | corroborated | 919.029 |
| 01-oneshot-custom | CLOCK_REALTIME | RELTIME | 1000000000 | 43.453439 | FAILED | 43.132714 to 43.685225 | corroborated | 958.803 |
| 01-oneshot-custom | CLOCK_MONOTONIC | RELTIME | 1000000000 | 87.804932 | FAILED | 87.652034 to 87.944411 | corroborated | 918.671 |
| 01-oneshot-custom | CLOCK_BOOTTIME | ABSTIME | 1000000000 | 90.728428 | FAILED | 90.519074 to 91.045185 | corroborated | 916.667 |
| 01-oneshot-custom | CLOCK_BOOTTIME | RELTIME | 1000000000 | 90.349020 | FAILED | 90.184641 to 90.484542 | corroborated | 916.667 |
| 01-oneshot-custom | CLOCK_REALTIME_ALARM | ABSTIME | 1000000000 | 90.301656 | FAILED | 90.131074 to 90.492151 | corroborated | 916.667 |
| 01-oneshot-custom | CLOCK_REALTIME_ALARM | RELTIME | 1000000000 | 48.623691 | FAILED | 48.391435 to 48.908618 | corroborated | 953.151 |
| 01-oneshot-custom | CLOCK_BOOTTIME_ALARM | RELTIME | 1000000000 | 90.457955 | FAILED | 90.226740 to 90.645556 | corroborated | 916.667 |
| 01-oneshot-custom | CLOCK_TAI | ABSTIME | 1000000000 | 90.515321 | FAILED | 90.341484 to 90.757376 | corroborated | 916.667 |
| 01-oneshot-custom | CLOCK_TAI | RELTIME | 1000000000 | 90.729925 | FAILED | 90.512164 to 90.951469 | corroborated | 916.666 |
| 02-oneshot-baseline | CLOCK_BOOTTIME | ABSTIME | 1000000000 | 40.682482 | FAILED | 40.281013 to 42.170116 | corroborated | 916.673 |
| 02-oneshot-custom | CLOCK_REALTIME | ABSTIME | 1000000000 | 89.719663 | FAILED | 89.532591 to 89.851297 | corroborated | 916.666 |
| 02-oneshot-custom | CLOCK_REALTIME | RELTIME | 1000000000 | 78.313201 | FAILED | 78.169401 to 78.489830 | corroborated | 926.939 |
| 02-oneshot-custom | CLOCK_MONOTONIC | ABSTIME | 1000000000 | 90.013507 | FAILED | 89.899964 to 90.159509 | corroborated | 916.667 |
| 02-oneshot-custom | CLOCK_MONOTONIC | RELTIME | 1000000000 | 90.095513 | FAILED | 89.943919 to 90.257706 | corroborated | 916.666 |
| 02-oneshot-custom | CLOCK_BOOTTIME | ABSTIME | 1000000000 | 90.369364 | FAILED | 90.214363 to 90.829012 | corroborated | 916.665 |
| 02-oneshot-custom | CLOCK_REALTIME_ALARM | ABSTIME | 1000000000 | 90.178035 | FAILED | 89.158129 to 90.340828 | corroborated | 916.667 |
| 02-oneshot-custom | CLOCK_REALTIME_ALARM | RELTIME | 1000000000 | 90.302798 | FAILED | 90.155030 to 90.418822 | corroborated | 916.667 |
| 02-oneshot-custom | CLOCK_BOOTTIME_ALARM | RELTIME | 1000000000 | 90.357541 | FAILED | 90.210185 to 90.539491 | corroborated | 916.667 |
| 02-oneshot-custom | CLOCK_TAI | ABSTIME | 1000000000 | 73.175875 | FAILED | 73.025633 to 73.298161 | corroborated | 931.195 |
| 02-oneshot-custom | CLOCK_TAI | RELTIME | 1000000000 | 90.362145 | FAILED | 90.149255 to 90.548674 | corroborated | 916.666 |
| 03-oneshot-custom | CLOCK_REALTIME | ABSTIME | 1000000000 | 89.800618 | FAILED | 89.395932 to 89.984661 | corroborated | 916.667 |
| 03-oneshot-custom | CLOCK_REALTIME | RELTIME | 1000000000 | 90.196010 | FAILED | 90.012685 to 90.396956 | corroborated | 916.666 |
| 03-oneshot-custom | CLOCK_MONOTONIC | ABSTIME | 1000000000 | 91.180151 | FAILED | 90.309249 to 91.563189 | corroborated | 916.666 |
| 03-oneshot-custom | CLOCK_MONOTONIC | RELTIME | 1000000000 | 90.445284 | FAILED | 90.277900 to 90.635489 | corroborated | 916.670 |
| 03-oneshot-custom | CLOCK_BOOTTIME | ABSTIME | 1000000000 | 90.977556 | FAILED | 90.584111 to 91.198018 | corroborated | 916.666 |
| 03-oneshot-custom | CLOCK_BOOTTIME | RELTIME | 1000000000 | 53.211738 | FAILED | 53.022502 to 53.381484 | corroborated | 950.116 |
| 03-oneshot-custom | CLOCK_REALTIME_ALARM | ABSTIME | 1000000000 | 57.640347 | FAILED | 57.409633 to 58.074006 | corroborated | 945.302 |
| 03-oneshot-custom | CLOCK_REALTIME_ALARM | RELTIME | 1000000000 | 90.374344 | FAILED | 90.175639 to 90.563697 | corroborated | 916.667 |
| 03-oneshot-custom | CLOCK_BOOTTIME_ALARM | RELTIME | 1000000000 | 90.574564 | FAILED | 90.375439 to 90.758348 | corroborated | 916.667 |
| 03-oneshot-custom | CLOCK_TAI | ABSTIME | 1000000000 | 90.734379 | FAILED | 90.418872 to 90.929914 | corroborated | 916.667 |
| 03-oneshot-custom | CLOCK_TAI | RELTIME | 1000000000 | 50.958331 | FAILED | 50.641399 to 51.385128 | corroborated | 951.601 |

## Comparison with recorded WSL runs

| Run | WSL failures | WSL rate | Same failed cases | Different inputs |
| --- | ---: | ---: | ---: | --- |
| 01-oneshot-baseline | 1/12 | 916.667 | 0 | image_sha256, shim_sha256, settings, probe |
| 01-oneshot-custom | 12/12 | 916.667 | 10 | kernel_sha256, image_sha256, shim_sha256, settings, probe |
| 02-oneshot-baseline | 1/12 | 916.667 | 0 | image_sha256, shim_sha256, settings, probe |
| 02-oneshot-custom | 12/12 | 916.667 | 10 | kernel_sha256, image_sha256, shim_sha256, settings, probe |
| 03-oneshot-baseline | 1/12 | 916.667 | 0 | image_sha256, shim_sha256, settings, probe |
| 03-oneshot-custom | 12/12 | 916.667 | 11 | kernel_sha256, image_sha256, shim_sha256, settings, probe |

Shared failures match clock, mode and duration. The WSL one-shot reference uses pair 07 for default ticks or 03 for periodic ticks. The WSL sleep control ran the stock guest alone. A second guest changes the load. Even matching binaries do not guarantee matching CPU features or scheduling.

RAW is a second interval measurement on the Linux host. Marker overhead, nested clocks and scheduling can affect it. This mode does not trace KVM deadlines or collect Windows receipts. A similar delay alone cannot identify its cause.

[Per-case evidence and capture identities](report.json)

## Kernel regression check

**INCONCLUSIVE** ([paired latency report](regression/report.md)). The primary timer verdict is independent of this comparison.
