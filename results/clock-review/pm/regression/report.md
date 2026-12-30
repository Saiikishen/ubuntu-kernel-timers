# TimerLab 1.1.0.dev0 | One-shot latency

**INCONCLUSIVE**

- Baseline `6.8.12-timerlab` (image SHA-256 `6f7ea3034b6d4bcab0addd1076944fdd56cfb83ffe6e5c3d1fda54043e33980b`)
- Candidate `6.8.12-timerlab` (image SHA-256 `86cd66e511dbcc53dbe8d3c067610b9d0f42f81982d61af44aeb118bf6d33da7`)

Across 3 paired rounds, the baseline guest reported **0/36** missed deadlines and the candidate guest reported **0/36**. 0 newly late, 0 recovered.

Of 12 clock and mode combinations, 0 regressed, 0 improved, 11 stayed the same and 1 were inconclusive.

Host wsl (6.6.87.2-microsoft-standard-WSL2), default guest ticks. 32/36 paired waits met the evidence requirements.

## Per-clock results

Medians include every round. The delta is the median of the differences within each pair (candidate minus baseline). Positive values mean the candidate guest reported more delay.

| Clock and mode | Baseline ms | Candidate ms | Delta ms | Eligible rounds | Slowdown votes | Finding |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| CLOCK_REALTIME ABSTIME | 1.348 | 0.872 | -0.471 | 3/3 | 0 | unchanged |
| CLOCK_REALTIME RELTIME | 0.611 | 0.841 | +0.285 | 3/3 | 0 | unchanged |
| CLOCK_MONOTONIC ABSTIME | 0.632 | 0.687 | +0.190 | 2/3 | 0 | unchanged |
| CLOCK_MONOTONIC RELTIME | 1.166 | 0.878 | -0.091 | 3/3 | 0 | unchanged |
| CLOCK_BOOTTIME ABSTIME | 0.765 | 0.524 | -0.060 | 3/3 | 0 | unchanged |
| CLOCK_BOOTTIME RELTIME | 0.939 | 0.537 | -0.437 | 2/3 | 0 | unchanged |
| CLOCK_REALTIME_ALARM ABSTIME | 0.617 | 0.808 | +0.138 | 3/3 | 0 | unchanged |
| CLOCK_REALTIME_ALARM RELTIME | 0.772 | 0.480 | -0.323 | 3/3 | 0 | unchanged |
| CLOCK_BOOTTIME_ALARM ABSTIME | 0.676 | 0.377 | -0.299 | 3/3 | 0 | unchanged |
| CLOCK_BOOTTIME_ALARM RELTIME | 0.766 | 0.656 | -0.180 | 3/3 | 0 | unchanged |
| CLOCK_TAI ABSTIME | 1.420 | 0.643 | -0.777 | 1/3 | 0 | inconclusive |
| CLOCK_TAI RELTIME | 0.962 | 0.530 | -0.433 | 3/3 | 0 | unchanged |

## How to interpret the result

A newly missed 40 ms limit or at least 2 ms extra delay counts as a slowdown. The reverse counts as an improvement. Only overlapping waits with supporting host RAW bounds from both inner and outer markers can vote. The adjusted clock rates must be within 1 ms per RAW second of 1,000 and each other.

At least 3 rounds are required. At least two thirds of all rounds must agree for each clock and mode. An isolated eligible slowdown or any newly missed deadline, even in an excluded pair, prevents a clean result for that case. This screen identifies repeatable changes under these conditions. It cannot establish which kernel change caused them.

Exclusions can overlap. host clock (2), raw delta (2).

[Kernel hashes and case evidence](report.json)
