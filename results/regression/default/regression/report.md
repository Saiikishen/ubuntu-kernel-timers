# TimerLab 1.1.0.dev0 | One-shot latency

**INCONCLUSIVE**

- Baseline `6.8.0-155-generic`
- Candidate `6.8.12-timerlab`

Across 3 paired rounds, the baseline guest reported **0/36** missed deadlines and the candidate guest reported **5/36**. 5 newly late, 0 recovered.

Of 12 clock and mode combinations, 0 regressed, 0 improved, 0 stayed the same and 12 were inconclusive.

Host wsl (6.6.87.2-microsoft-standard-WSL2), default guest ticks. 0/36 paired waits met the evidence requirements.

## Per-clock results

Medians include every round. The delta is the median of the differences within each pair (candidate minus baseline). Positive values mean the candidate guest reported more delay.

| Clock and mode | Baseline ms | Candidate ms | Delta ms | Eligible rounds | Slowdown votes | Finding |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| CLOCK_REALTIME ABSTIME | 0.693 | 41.855 | +32.233 | 0/3 | 0 | inconclusive |
| CLOCK_REALTIME RELTIME | 0.577 | 1.123 | +0.626 | 0/3 | 0 | inconclusive |
| CLOCK_MONOTONIC ABSTIME | 0.312 | 10.163 | +9.851 | 0/3 | 0 | inconclusive |
| CLOCK_MONOTONIC RELTIME | 0.246 | 1.166 | +0.919 | 0/3 | 0 | inconclusive |
| CLOCK_BOOTTIME ABSTIME | 0.859 | 27.613 | +22.568 | 0/3 | 0 | inconclusive |
| CLOCK_BOOTTIME RELTIME | 0.728 | 1.300 | +0.593 | 0/3 | 0 | inconclusive |
| CLOCK_REALTIME_ALARM ABSTIME | 5.644 | 14.579 | +8.935 | 0/3 | 0 | inconclusive |
| CLOCK_REALTIME_ALARM RELTIME | 6.385 | 1.571 | +0.635 | 0/3 | 0 | inconclusive |
| CLOCK_BOOTTIME_ALARM ABSTIME | 3.082 | 11.276 | +8.832 | 0/3 | 0 | inconclusive |
| CLOCK_BOOTTIME_ALARM RELTIME | 8.537 | 14.751 | +6.214 | 0/3 | 0 | inconclusive |
| CLOCK_TAI ABSTIME | 0.257 | 1.136 | +0.945 | 0/3 | 0 | inconclusive |
| CLOCK_TAI RELTIME | 16.492 | 34.732 | +18.240 | 0/3 | 0 | inconclusive |

## How to interpret the result

A newly missed 40 ms limit or at least 2 ms extra delay counts as a slowdown. The reverse counts as an improvement. Only overlapping waits with supporting host RAW bounds from both inner and outer markers can vote. The adjusted clock rates must be within 1 ms per RAW second of 1,000 and each other.

At least 3 rounds are required. At least two thirds of all rounds must agree for each clock and mode. An isolated eligible slowdown or any newly missed deadline, even in an excluded pair, prevents a clean result for that case. This screen identifies repeatable changes under these conditions. It cannot establish which kernel change caused them.

Exclusions can overlap. host clock (23), missing inner markers (36), rate mismatch (7), raw verdict (5).

## Changes at the 40 ms limit

| Round | Clock and mode | Baseline ms | Candidate ms | Host rate, baseline / candidate | Exclusions |
| ---: | --- | ---: | ---: | ---: | --- |
| 2 | CLOCK_REALTIME ABSTIME | 0.693 | 41.855 | 993.874 / 959.010 | missing_inner_markers, host_clock, rate_mismatch, raw_verdict |
| 3 | CLOCK_REALTIME ABSTIME | 17.386 | 49.619 | 952.306 / 952.308 | missing_inner_markers, host_clock, raw_verdict |
| 1 | CLOCK_REALTIME_ALARM ABSTIME | 24.043 | 67.794 | 935.878 / 935.878 | missing_inner_markers, host_clock, raw_verdict |
| 3 | CLOCK_REALTIME_ALARM RELTIME | 31.089 | 90.660 | 915.944 / 915.944 | missing_inner_markers, host_clock, raw_verdict |
| 3 | CLOCK_TAI RELTIME | 29.563 | 78.382 | 952.583 / 927.587 | missing_inner_markers, host_clock, rate_mismatch, raw_verdict |

[Kernel hashes and case evidence](report.json)
