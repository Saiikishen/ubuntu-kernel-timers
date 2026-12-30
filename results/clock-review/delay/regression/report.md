# TimerLab 1.1.0.dev0 | One-shot latency

**REGRESSION**

- Baseline `6.8.12-timerlab` (image SHA-256 `6f7ea3034b6d4bcab0addd1076944fdd56cfb83ffe6e5c3d1fda54043e33980b`)
- Candidate `6.8.12-timerlab` (image SHA-256 `a1c68cb0ef1cdb5c5e215a624daa45330d247b5608647f63b61dca7a5fff01e7`)

Across 3 paired rounds, the baseline guest reported **0/36** missed deadlines and the candidate guest reported **36/36**. 36 newly late, 0 recovered.

Of 12 clock and mode combinations, 7 regressed, 0 improved, 0 stayed the same and 5 were inconclusive.

Host wsl (6.6.87.2-microsoft-standard-WSL2), periodic guest ticks. 18/36 paired waits met the evidence requirements.

## Per-clock results

Medians include every round. The delta is the median of the differences within each pair (candidate minus baseline). Positive values mean the candidate guest reported more delay.

| Clock and mode | Baseline ms | Candidate ms | Delta ms | Eligible rounds | Slowdown votes | Finding |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| CLOCK_REALTIME ABSTIME | 0.400 | 60.426 | +60.004 | 1/3 | 1 | inconclusive |
| CLOCK_REALTIME RELTIME | 0.443 | 60.413 | +59.964 | 1/3 | 1 | inconclusive |
| CLOCK_MONOTONIC ABSTIME | 0.545 | 60.402 | +59.991 | 0/3 | 0 | inconclusive |
| CLOCK_MONOTONIC RELTIME | 0.494 | 60.529 | +60.027 | 1/3 | 1 | inconclusive |
| CLOCK_BOOTTIME ABSTIME | 0.494 | 60.426 | +60.036 | 2/3 | 2 | regression |
| CLOCK_BOOTTIME RELTIME | 0.572 | 60.569 | +60.113 | 2/3 | 2 | regression |
| CLOCK_REALTIME_ALARM ABSTIME | 0.421 | 60.561 | +60.199 | 1/3 | 1 | inconclusive |
| CLOCK_REALTIME_ALARM RELTIME | 0.530 | 60.514 | +59.977 | 2/3 | 2 | regression |
| CLOCK_BOOTTIME_ALARM ABSTIME | 0.373 | 60.376 | +60.001 | 2/3 | 2 | regression |
| CLOCK_BOOTTIME_ALARM RELTIME | 0.601 | 60.605 | +60.004 | 2/3 | 2 | regression |
| CLOCK_TAI ABSTIME | 0.428 | 60.403 | +60.033 | 2/3 | 2 | regression |
| CLOCK_TAI RELTIME | 1.220 | 60.540 | +59.379 | 2/3 | 2 | regression |

## How to interpret the result

A newly missed 40 ms limit or at least 2 ms extra delay counts as a slowdown. The reverse counts as an improvement. Only overlapping waits with supporting host RAW bounds from both inner and outer markers can vote. The adjusted clock rates must be within 1 ms per RAW second of 1,000 and each other.

At least 3 rounds are required. At least two thirds of all rounds must agree for each clock and mode. An isolated eligible slowdown or any newly missed deadline, even in an excluded pair, prevents a clean result for that case. This screen identifies repeatable changes under these conditions. It cannot establish which kernel change caused them.

Exclusions can overlap. host clock (18), rate mismatch (4).

## Changes at the 40 ms limit

| Round | Clock and mode | Baseline ms | Candidate ms | Host rate, baseline / candidate | Exclusions |
| ---: | --- | ---: | ---: | ---: | --- |
| 1 | CLOCK_REALTIME ABSTIME | 1.031 | 60.604 | 954.033 / 954.033 | host_clock |
| 2 | CLOCK_REALTIME ABSTIME | 0.361 | 60.365 | 1001.681 / 1001.678 | host_clock |
| 3 | CLOCK_REALTIME ABSTIME | 0.400 | 60.426 | 999.370 / 999.322 | None |
| 1 | CLOCK_REALTIME RELTIME | 0.636 | 60.558 | 1074.455 / 1026.868 | host_clock, rate_mismatch |
| 2 | CLOCK_REALTIME RELTIME | 0.443 | 60.408 | 990.846 / 990.845 | host_clock |
| 3 | CLOCK_REALTIME RELTIME | 0.393 | 60.413 | 1000.156 / 1000.156 | None |
| 1 | CLOCK_MONOTONIC ABSTIME | 0.545 | 60.662 | 1083.333 / 1083.336 | host_clock |
| 2 | CLOCK_MONOTONIC ABSTIME | 0.638 | 60.294 | 998.437 / 998.411 | host_clock |
| 3 | CLOCK_MONOTONIC ABSTIME | 0.412 | 60.402 | 998.682 / 998.718 | host_clock |
| 1 | CLOCK_MONOTONIC RELTIME | 0.494 | 60.548 | 1083.333 / 1083.333 | host_clock |
| 2 | CLOCK_MONOTONIC RELTIME | 0.502 | 60.529 | 996.569 / 996.570 | host_clock |
| 3 | CLOCK_MONOTONIC RELTIME | 0.493 | 60.435 | 999.386 / 999.388 | None |
| 1 | CLOCK_BOOTTIME ABSTIME | 0.390 | 60.426 | 949.948 / 972.027 | host_clock, rate_mismatch |
| 2 | CLOCK_BOOTTIME ABSTIME | 0.494 | 60.375 | 999.379 / 999.380 | None |
| 3 | CLOCK_BOOTTIME ABSTIME | 0.687 | 61.285 | 999.619 / 999.605 | None |
| 1 | CLOCK_BOOTTIME RELTIME | 0.581 | 60.473 | 972.928 / 951.748 | host_clock, rate_mismatch |
| 2 | CLOCK_BOOTTIME RELTIME | 0.572 | 60.719 | 999.551 / 999.550 | None |
| 3 | CLOCK_BOOTTIME RELTIME | 0.456 | 60.569 | 1000.601 / 1000.602 | None |
| 1 | CLOCK_REALTIME_ALARM ABSTIME | 0.362 | 60.561 | 927.450 / 927.449 | host_clock |
| 2 | CLOCK_REALTIME_ALARM ABSTIME | 0.437 | 60.674 | 1001.865 / 1001.866 | host_clock |
| 3 | CLOCK_REALTIME_ALARM ABSTIME | 0.421 | 60.369 | 999.710 / 999.711 | None |
| 1 | CLOCK_REALTIME_ALARM RELTIME | 0.504 | 60.539 | 1000.000 / 1000.000 | None |
| 2 | CLOCK_REALTIME_ALARM RELTIME | 0.555 | 60.514 | 1006.428 / 1006.429 | host_clock |
| 3 | CLOCK_REALTIME_ALARM RELTIME | 0.530 | 60.506 | 1000.636 / 1000.636 | None |
| 1 | CLOCK_BOOTTIME_ALARM ABSTIME | 0.373 | 60.365 | 977.385 / 977.386 | host_clock |
| 2 | CLOCK_BOOTTIME_ALARM ABSTIME | 0.376 | 60.376 | 999.829 / 999.829 | None |
| 3 | CLOCK_BOOTTIME_ALARM ABSTIME | 0.352 | 60.438 | 1000.867 / 1000.925 | None |
| 1 | CLOCK_BOOTTIME_ALARM RELTIME | 1.686 | 60.594 | 1023.084 / 1004.242 | host_clock, rate_mismatch |
| 2 | CLOCK_BOOTTIME_ALARM RELTIME | 0.601 | 60.605 | 1000.226 / 1000.225 | None |
| 3 | CLOCK_BOOTTIME_ALARM RELTIME | 0.478 | 60.617 | 1000.163 / 1000.163 | None |
| 1 | CLOCK_TAI ABSTIME | 0.328 | 60.381 | 1014.542 / 1015.366 | host_clock |
| 2 | CLOCK_TAI ABSTIME | 0.463 | 60.403 | 1000.155 / 1000.153 | None |
| 3 | CLOCK_TAI ABSTIME | 0.428 | 60.461 | 1000.245 / 1000.244 | None |
| 1 | CLOCK_TAI RELTIME | 1.220 | 60.464 | 1010.384 / 1010.810 | host_clock |
| 2 | CLOCK_TAI RELTIME | 0.570 | 60.540 | 1000.150 / 1000.150 | None |
| 3 | CLOCK_TAI RELTIME | 1.717 | 61.096 | 1000.279 / 1000.279 | None |

[Kernel hashes and case evidence](report.json)
