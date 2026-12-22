# TimerLab 1.1.0.dev0 | One-shot latency

**INCONCLUSIVE**

Stock `6.8.0-155-generic` compared with custom `6.8.12-timerlab`.

Across 3 paired rounds, stock missed **0/36** deadlines and custom missed **5/36**. 5 newly late, 0 recovered.

Of 12 clock and mode combinations, 0 regressed, 0 improved, 4 stayed the same and 8 were inconclusive.

Host wsl (6.6.87.2-microsoft-standard-WSL2), default guest ticks. 14/36 paired waits met the evidence requirements.

## Per-clock results

Medians include every round. The delta is the median of paired custom minus stock times. Positive values mean the custom kernel woke later.

| Clock and mode | Stock ms | Custom ms | Delta ms | Eligible rounds | Finding |
| --- | ---: | ---: | ---: | ---: | --- |
| CLOCK_REALTIME ABSTIME | 0.693 | 41.855 | +32.233 | 1/3 | inconclusive |
| CLOCK_REALTIME RELTIME | 0.577 | 1.123 | +0.626 | 2/3 | unchanged |
| CLOCK_MONOTONIC ABSTIME | 0.312 | 10.163 | +9.851 | 1/3 | inconclusive |
| CLOCK_MONOTONIC RELTIME | 0.246 | 1.166 | +0.919 | 2/3 | unchanged |
| CLOCK_BOOTTIME ABSTIME | 0.859 | 27.613 | +22.568 | 1/3 | inconclusive |
| CLOCK_BOOTTIME RELTIME | 0.728 | 1.300 | +0.593 | 2/3 | unchanged |
| CLOCK_REALTIME_ALARM ABSTIME | 5.644 | 14.579 | +8.935 | 1/3 | inconclusive |
| CLOCK_REALTIME_ALARM RELTIME | 6.385 | 1.571 | +0.635 | 1/3 | inconclusive |
| CLOCK_BOOTTIME_ALARM ABSTIME | 3.082 | 11.276 | +8.832 | 0/3 | inconclusive |
| CLOCK_BOOTTIME_ALARM RELTIME | 8.537 | 14.751 | +6.214 | 1/3 | inconclusive |
| CLOCK_TAI ABSTIME | 0.257 | 1.136 | +0.945 | 2/3 | unchanged |
| CLOCK_TAI RELTIME | 16.492 | 34.732 | +18.240 | 0/3 | inconclusive |

## How to interpret the result

A newly missed 40 ms limit or at least 10 ms extra delay counts as a slowdown. The reverse counts as an improvement. Only overlapping waits with supporting host RAW measurements count toward the decision. The adjusted clock rates must be within 5 ms per RAW second of 1,000 and each other.

At least 3 rounds are required. At least two thirds of all rounds must agree for each clock and mode. This screen identifies repeatable changes under these conditions. It cannot establish which kernel change caused them.

Exclusions can overlap. host clock (22), rate mismatch (4).

## Changes at the 40 ms limit

| Round | Clock and mode | Stock ms | Custom ms | Host rate, stock / custom | Exclusions |
| ---: | --- | ---: | ---: | ---: | --- |
| 2 | CLOCK_REALTIME ABSTIME | 0.693 | 41.855 | 993.874 / 959.010 | host_clock, rate_mismatch |
| 3 | CLOCK_REALTIME ABSTIME | 17.386 | 49.619 | 952.306 / 952.308 | host_clock |
| 1 | CLOCK_REALTIME_ALARM ABSTIME | 24.043 | 67.794 | 935.878 / 935.878 | host_clock |
| 3 | CLOCK_REALTIME_ALARM RELTIME | 31.089 | 90.660 | 915.944 / 915.944 | host_clock |
| 3 | CLOCK_TAI RELTIME | 29.563 | 78.382 | 952.583 / 927.587 | host_clock, rate_mismatch |

[Kernel hashes and case evidence](report.json)
