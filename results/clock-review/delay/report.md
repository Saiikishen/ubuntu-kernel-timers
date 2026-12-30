# TimerLab 1.1.0.dev0 | Linux/KVM

**FAIL** across 6 guest boots. The host ran 6.6.87.2-microsoft-standard-WSL2 using tsc. Guest machine pc-i440fx-10.0, periodic idle ticks.

This is a WSL control. It cannot establish behaviour outside WSL.

**One-shot only.** The guest skipped periodic set-timer-lat cases. The idle tick setting is independent of this selection.

**CPU pinning.** The QEMU launchers requested `--pin-cpus 2,4:8,10` in launch order. Each mask covers the entire VM and leaves the host free to schedule other tasks there.
Paired guests use the first mask for baseline and the second for custom on odd rounds, then swap masks on even rounds. A solo guest always uses the first mask.

## Observed delays

| Run | Probe failures | RAW corroborates failure | RAW agrees | Max excess | MONO ms per RAW s | Tick (us) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [01-oneshot-baseline](01-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 1.686 ms | 1005.192 | 9274, 9389, 9540, 9774, 9986, 10000, 10023, 10833 |
| [01-oneshot-custom](01-oneshot-custom/timers.tap) | 12/12 | 12 | 12/12 | 60.662 ms | 1002.121 | 9274, 9389, 9540, 9774, 9986, 10000, 10023, 10833 |
| [02-oneshot-baseline](02-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 0.638 ms | 999.990 | 9900, 9974, 10000, 10003, 10022, 10067 |
| [02-oneshot-custom](02-oneshot-custom/timers.tap) | 12/12 | 12 | 12/12 | 60.719 ms | 999.989 | 9900, 9974, 10000, 10003, 10022, 10067 |
| [03-oneshot-baseline](03-oneshot-baseline/timers.tap) | 0/12 | 0 | 12/12 | 1.717 ms | 1000.160 | 9992, 9995, 10001, 10002, 10003, 10004, 10010, 10011, 10014 |
| [03-oneshot-custom](03-oneshot-custom/timers.tap) | 12/12 | 12 | 12/12 | 61.285 ms | 1000.160 | 9992, 9995, 10001, 10002, 10003, 10004, 10010, 10011, 10014 |

In round 01, 12/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

In round 02, 12/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

In round 03, 12/12 matched one-shot outer marker windows overlapped in host RAW time. Overlap of these windows does not establish simultaneous guest waits.

Each one-shot case fails at 40 ms or more. Each nsleep group averages ten sleeps and fails above 40 ms. Probe counts preserve the guest verdicts. Outer markers can establish a pass and inner markers can establish a failure. For nsleep, the relative loop has inner markers and absolute calls have outer markers. The rate is the median for one-second measurements.

## Failures and marker discrepancies

| Run | Clock | Mode | Request (ns) | Guest (ms) | Probe | RAW bounds (ms) | Host check | MONO ms per RAW s |
| --- | --- | --- | ---: | ---: | --- | ---: | --- | ---: |
| 01-oneshot-custom | CLOCK_REALTIME | ABSTIME | 1000000000 | 60.603785 | FAILED | 60.454485 to 61.379314 | corroborated | 954.033 |
| 01-oneshot-custom | CLOCK_REALTIME | RELTIME | 1000000000 | 60.557558 | FAILED | 60.370736 to 60.688811 | corroborated | 1026.868 |
| 01-oneshot-custom | CLOCK_MONOTONIC | ABSTIME | 1000000000 | 60.662071 | FAILED | 60.414765 to 60.892243 | corroborated | 1083.336 |
| 01-oneshot-custom | CLOCK_MONOTONIC | RELTIME | 1000000000 | 60.547988 | FAILED | 60.383390 to 60.678021 | corroborated | 1083.333 |
| 01-oneshot-custom | CLOCK_BOOTTIME | ABSTIME | 1000000000 | 60.426227 | FAILED | 60.239607 to 60.546441 | corroborated | 972.027 |
| 01-oneshot-custom | CLOCK_BOOTTIME | RELTIME | 1000000000 | 60.472621 | FAILED | 60.314655 to 60.580049 | corroborated | 951.748 |
| 01-oneshot-custom | CLOCK_REALTIME_ALARM | ABSTIME | 1000000000 | 60.560713 | FAILED | 60.356830 to 60.694843 | corroborated | 927.449 |
| 01-oneshot-custom | CLOCK_REALTIME_ALARM | RELTIME | 1000000000 | 60.539153 | FAILED | 60.366959 to 60.742243 | corroborated | 1000.000 |
| 01-oneshot-custom | CLOCK_BOOTTIME_ALARM | ABSTIME | 1000000000 | 60.364941 | FAILED | 60.248854 to 60.522536 | corroborated | 977.386 |
| 01-oneshot-custom | CLOCK_BOOTTIME_ALARM | RELTIME | 1000000000 | 60.593996 | FAILED | 60.459065 to 60.717045 | corroborated | 1004.242 |
| 01-oneshot-custom | CLOCK_TAI | ABSTIME | 1000000000 | 60.380771 | FAILED | 60.234096 to 60.545639 | corroborated | 1015.366 |
| 01-oneshot-custom | CLOCK_TAI | RELTIME | 1000000000 | 60.464100 | FAILED | 60.320791 to 61.662102 | corroborated | 1010.810 |
| 02-oneshot-custom | CLOCK_REALTIME | ABSTIME | 1000000000 | 60.364555 | FAILED | 60.231216 to 60.470331 | corroborated | 1001.678 |
| 02-oneshot-custom | CLOCK_REALTIME | RELTIME | 1000000000 | 60.407512 | FAILED | 60.282328 to 60.557692 | corroborated | 990.845 |
| 02-oneshot-custom | CLOCK_MONOTONIC | ABSTIME | 1000000000 | 60.294142 | FAILED | 60.184047 to 60.464971 | corroborated | 998.411 |
| 02-oneshot-custom | CLOCK_MONOTONIC | RELTIME | 1000000000 | 60.529314 | FAILED | 60.354285 to 60.698550 | corroborated | 996.570 |
| 02-oneshot-custom | CLOCK_BOOTTIME | ABSTIME | 1000000000 | 60.374774 | FAILED | 60.218661 to 60.506439 | corroborated | 999.380 |
| 02-oneshot-custom | CLOCK_BOOTTIME | RELTIME | 1000000000 | 60.718930 | FAILED | 60.516067 to 60.905508 | corroborated | 999.550 |
| 02-oneshot-custom | CLOCK_REALTIME_ALARM | ABSTIME | 1000000000 | 60.674328 | FAILED | 60.265645 to 61.317736 | corroborated | 1001.866 |
| 02-oneshot-custom | CLOCK_REALTIME_ALARM | RELTIME | 1000000000 | 60.513733 | FAILED | 60.372330 to 60.682599 | corroborated | 1006.429 |
| 02-oneshot-custom | CLOCK_BOOTTIME_ALARM | ABSTIME | 1000000000 | 60.376313 | FAILED | 60.245749 to 60.528767 | corroborated | 999.829 |
| 02-oneshot-custom | CLOCK_BOOTTIME_ALARM | RELTIME | 1000000000 | 60.604641 | FAILED | 60.417269 to 60.737699 | corroborated | 1000.225 |
| 02-oneshot-custom | CLOCK_TAI | ABSTIME | 1000000000 | 60.402523 | FAILED | 60.242602 to 60.644587 | corroborated | 1000.153 |
| 02-oneshot-custom | CLOCK_TAI | RELTIME | 1000000000 | 60.539839 | FAILED | 60.370121 to 60.676404 | corroborated | 1000.150 |
| 03-oneshot-custom | CLOCK_REALTIME | ABSTIME | 1000000000 | 60.426408 | FAILED | 60.250037 to 60.514360 | corroborated | 999.322 |
| 03-oneshot-custom | CLOCK_REALTIME | RELTIME | 1000000000 | 60.413152 | FAILED | 60.268842 to 60.531602 | corroborated | 1000.156 |
| 03-oneshot-custom | CLOCK_MONOTONIC | ABSTIME | 1000000000 | 60.402483 | FAILED | 60.260857 to 60.530530 | corroborated | 998.718 |
| 03-oneshot-custom | CLOCK_MONOTONIC | RELTIME | 1000000000 | 60.435480 | FAILED | 60.292182 to 60.581953 | corroborated | 999.388 |
| 03-oneshot-custom | CLOCK_BOOTTIME | ABSTIME | 1000000000 | 61.285411 | FAILED | 60.868493 to 61.889805 | corroborated | 999.605 |
| 03-oneshot-custom | CLOCK_BOOTTIME | RELTIME | 1000000000 | 60.568553 | FAILED | 60.317901 to 60.822410 | corroborated | 1000.602 |
| 03-oneshot-custom | CLOCK_REALTIME_ALARM | ABSTIME | 1000000000 | 60.368803 | FAILED | 60.190148 to 60.516218 | corroborated | 999.711 |
| 03-oneshot-custom | CLOCK_REALTIME_ALARM | RELTIME | 1000000000 | 60.506195 | FAILED | 60.322344 to 60.631548 | corroborated | 1000.636 |
| 03-oneshot-custom | CLOCK_BOOTTIME_ALARM | ABSTIME | 1000000000 | 60.438480 | FAILED | 60.246149 to 60.583210 | corroborated | 1000.925 |
| 03-oneshot-custom | CLOCK_BOOTTIME_ALARM | RELTIME | 1000000000 | 60.616539 | FAILED | 60.457030 to 60.786837 | corroborated | 1000.163 |
| 03-oneshot-custom | CLOCK_TAI | ABSTIME | 1000000000 | 60.460633 | FAILED | 60.279753 to 60.656189 | corroborated | 1000.244 |
| 03-oneshot-custom | CLOCK_TAI | RELTIME | 1000000000 | 61.095991 | FAILED | 60.839878 to 61.306486 | corroborated | 1000.279 |

## Comparison with recorded WSL runs

| Run | WSL failures | WSL rate | Same failed cases | Different inputs |
| --- | ---: | ---: | ---: | --- |
| 01-oneshot-baseline | 0/12 | 916.667 | 0 | kernel_sha256, image_sha256, shim_sha256, settings, probe |
| 01-oneshot-custom | 0/12 | 916.667 | 0 | kernel_sha256, image_sha256, shim_sha256, settings, probe |
| 02-oneshot-baseline | 0/12 | 916.667 | 0 | kernel_sha256, image_sha256, shim_sha256, settings, probe |
| 02-oneshot-custom | 0/12 | 916.667 | 0 | kernel_sha256, image_sha256, shim_sha256, settings, probe |
| 03-oneshot-baseline | 0/12 | 916.667 | 0 | kernel_sha256, image_sha256, shim_sha256, settings, probe |
| 03-oneshot-custom | 0/12 | 916.667 | 0 | kernel_sha256, image_sha256, shim_sha256, settings, probe |

Shared failures match clock, mode and duration. The WSL one-shot reference uses pair 07 for default ticks or 03 for periodic ticks. The WSL sleep control ran the stock guest alone. A second guest changes the load. Even matching binaries do not guarantee matching CPU features or scheduling.

RAW is a second interval measurement on the Linux host. Marker overhead, nested clocks and scheduling can affect it. This mode does not trace KVM deadlines or collect Windows receipts. A similar delay alone cannot identify its cause.

[Per-case evidence and capture identities](report.json)

## Kernel regression check

**REGRESSION** ([paired latency report](regression/report.md)). The primary timer verdict is independent of this comparison.
