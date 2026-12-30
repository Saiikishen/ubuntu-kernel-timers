# TimerLab 1.1.0.dev0 | One-shot latency

**INCONCLUSIVE**

- Baseline `6.8.0-155-generic`
- Candidate `6.8.12-timerlab`

Across 3 paired rounds, the baseline guest reported **1/36** missed deadlines and the candidate guest reported **31/36**. 30 newly late, 0 recovered.

Of 12 clock and mode combinations, 0 regressed, 0 improved, 0 stayed the same and 12 were inconclusive.

Host wsl (6.6.87.2-microsoft-standard-WSL2), default guest ticks. 1/36 paired waits met the evidence requirements.

## Per-clock results

Medians include every round. The delta is the median of the differences within each pair (candidate minus baseline). Positive values mean the candidate guest reported more delay.

| Clock and mode | Baseline ms | Candidate ms | Delta ms | Eligible rounds | Slowdown votes | Finding |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| CLOCK_REALTIME ABSTIME | 15.377 | 89.720 | +74.343 | 0/3 | 0 | inconclusive |
| CLOCK_REALTIME RELTIME | 7.473 | 78.313 | +70.841 | 0/3 | 0 | inconclusive |
| CLOCK_MONOTONIC ABSTIME | 20.630 | 90.014 | +59.327 | 0/3 | 0 | inconclusive |
| CLOCK_MONOTONIC RELTIME | 30.068 | 90.096 | +60.028 | 0/3 | 0 | inconclusive |
| CLOCK_BOOTTIME ABSTIME | 30.901 | 90.728 | +60.077 | 0/3 | 0 | inconclusive |
| CLOCK_BOOTTIME RELTIME | 20.312 | 53.212 | +32.900 | 0/3 | 0 | inconclusive |
| CLOCK_REALTIME_ALARM ABSTIME | 16.412 | 90.178 | +53.585 | 0/3 | 0 | inconclusive |
| CLOCK_REALTIME_ALARM RELTIME | 25.035 | 90.303 | +58.081 | 0/3 | 0 | inconclusive |
| CLOCK_BOOTTIME_ALARM ABSTIME | 5.351 | 29.880 | +0.774 | 1/3 | 0 | inconclusive |
| CLOCK_BOOTTIME_ALARM RELTIME | 29.526 | 90.458 | +60.831 | 0/3 | 0 | inconclusive |
| CLOCK_TAI ABSTIME | 23.489 | 90.515 | +67.027 | 0/3 | 0 | inconclusive |
| CLOCK_TAI RELTIME | 29.988 | 90.362 | +60.742 | 0/3 | 0 | inconclusive |

## How to interpret the result

A newly missed 40 ms limit or at least 2 ms extra delay counts as a slowdown. The reverse counts as an improvement. Only overlapping waits with supporting host RAW bounds from both inner and outer markers can vote. The adjusted clock rates must be within 1 ms per RAW second of 1,000 and each other.

At least 3 rounds are required. At least two thirds of all rounds must agree for each clock and mode. An isolated eligible slowdown or any newly missed deadline, even in an excluded pair, prevents a clean result for that case. This screen identifies repeatable changes under these conditions. It cannot establish which kernel change caused them.

Exclusions can overlap. host clock (35), no overlap (8), rate mismatch (12), raw delta (1).

## Changes at the 40 ms limit

| Round | Clock and mode | Baseline ms | Candidate ms | Host rate, baseline / candidate | Exclusions |
| ---: | --- | ---: | ---: | ---: | --- |
| 1 | CLOCK_REALTIME ABSTIME | 3.874 | 86.490 | 983.053 / 919.029 | host_clock, rate_mismatch |
| 2 | CLOCK_REALTIME ABSTIME | 15.377 | 89.720 | 916.666 / 916.666 | host_clock |
| 3 | CLOCK_REALTIME ABSTIME | 31.702 | 89.801 | 916.667 / 916.667 | host_clock |
| 1 | CLOCK_REALTIME RELTIME | 18.150 | 43.453 | 958.803 / 958.803 | host_clock |
| 2 | CLOCK_REALTIME RELTIME | 7.473 | 78.313 | 926.942 / 926.939 | host_clock |
| 3 | CLOCK_REALTIME RELTIME | 3.389 | 90.196 | 935.522 / 916.666 | host_clock, rate_mismatch |
| 2 | CLOCK_MONOTONIC ABSTIME | 30.687 | 90.014 | 929.391 / 916.667 | host_clock, rate_mismatch |
| 3 | CLOCK_MONOTONIC ABSTIME | 2.836 | 91.180 | 916.667 / 916.666 | host_clock |
| 1 | CLOCK_MONOTONIC RELTIME | 32.709 | 87.805 | 918.671 / 918.671 | host_clock |
| 2 | CLOCK_MONOTONIC RELTIME | 30.068 | 90.096 | 916.666 / 916.666 | host_clock |
| 3 | CLOCK_MONOTONIC RELTIME | 29.633 | 90.445 | 916.666 / 916.670 | host_clock |
| 1 | CLOCK_BOOTTIME ABSTIME | 29.665 | 90.728 | 916.667 / 916.667 | host_clock |
| 3 | CLOCK_BOOTTIME ABSTIME | 30.901 | 90.978 | 916.667 / 916.666 | host_clock |
| 1 | CLOCK_BOOTTIME RELTIME | 30.555 | 90.349 | 916.667 / 916.667 | host_clock |
| 3 | CLOCK_BOOTTIME RELTIME | 20.312 | 53.212 | 945.303 / 950.116 | host_clock, rate_mismatch |
| 1 | CLOCK_REALTIME_ALARM ABSTIME | 5.125 | 90.302 | 916.666 / 916.667 | host_clock |
| 2 | CLOCK_REALTIME_ALARM ABSTIME | 36.593 | 90.178 | 916.668 / 916.667 | host_clock |
| 3 | CLOCK_REALTIME_ALARM ABSTIME | 16.412 | 57.640 | 945.308 / 945.302 | host_clock |
| 1 | CLOCK_REALTIME_ALARM RELTIME | 25.035 | 48.624 | 916.667 / 953.151 | host_clock, rate_mismatch |
| 2 | CLOCK_REALTIME_ALARM RELTIME | 32.222 | 90.303 | 945.334 / 916.667 | no_overlap, host_clock, rate_mismatch |
| 3 | CLOCK_REALTIME_ALARM RELTIME | 20.603 | 90.374 | 916.667 / 916.667 | host_clock |
| 1 | CLOCK_BOOTTIME_ALARM RELTIME | 29.493 | 90.458 | 916.667 / 916.667 | no_overlap, host_clock |
| 2 | CLOCK_BOOTTIME_ALARM RELTIME | 29.526 | 90.358 | 916.666 / 916.667 | no_overlap, host_clock |
| 3 | CLOCK_BOOTTIME_ALARM RELTIME | 29.861 | 90.575 | 916.666 / 916.667 | host_clock |
| 1 | CLOCK_TAI ABSTIME | 23.489 | 90.515 | 916.667 / 916.667 | no_overlap, host_clock |
| 2 | CLOCK_TAI ABSTIME | 30.377 | 73.176 | 916.667 / 931.195 | no_overlap, host_clock, rate_mismatch |
| 3 | CLOCK_TAI ABSTIME | 22.262 | 90.734 | 916.666 / 916.667 | host_clock |
| 1 | CLOCK_TAI RELTIME | 29.988 | 90.730 | 916.667 / 916.666 | no_overlap, host_clock |
| 2 | CLOCK_TAI RELTIME | 29.458 | 90.362 | 916.668 / 916.666 | no_overlap, host_clock |
| 3 | CLOCK_TAI RELTIME | 34.425 | 50.958 | 916.666 / 951.601 | host_clock, rate_mismatch |

[Kernel hashes and case evidence](report.json)
