# TimerLab 1.1.0.dev0 | One-shot latency

**NO_REGRESSION**

- Baseline `6.8.12-timerlab` (image SHA-256 `6f7ea3034b6d4bcab0addd1076944fdd56cfb83ffe6e5c3d1fda54043e33980b`)
- Candidate `6.8.12-timerlab` (image SHA-256 `421b9705a473194575c90e101bf4d0253c6ec7c4fcabdce12beb80f0cb0c460f`)

Across 3 paired rounds, the baseline guest reported **0/36** missed deadlines and the candidate guest reported **0/36**. 0 newly late, 0 recovered.

Of 12 clock and mode combinations, 0 regressed, 0 improved, 12 stayed the same and 0 were inconclusive.

Host wsl (6.6.87.2-microsoft-standard-WSL2), default guest ticks. 33/36 paired waits met the evidence requirements.

## Per-clock results

Medians include every round. The delta is the median of the differences within each pair (candidate minus baseline). Positive values mean the candidate guest reported more delay.

| Clock and mode | Baseline ms | Candidate ms | Delta ms | Eligible rounds | Slowdown votes | Finding |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| CLOCK_REALTIME ABSTIME | 0.622 | 0.513 | +0.104 | 3/3 | 0 | unchanged |
| CLOCK_REALTIME RELTIME | 0.547 | 0.718 | +0.171 | 3/3 | 0 | unchanged |
| CLOCK_MONOTONIC ABSTIME | 0.471 | 0.385 | -0.076 | 3/3 | 0 | unchanged |
| CLOCK_MONOTONIC RELTIME | 0.777 | 0.990 | +0.316 | 2/3 | 0 | unchanged |
| CLOCK_BOOTTIME ABSTIME | 0.897 | 0.961 | -0.122 | 3/3 | 0 | unchanged |
| CLOCK_BOOTTIME RELTIME | 1.247 | 1.320 | +0.106 | 3/3 | 0 | unchanged |
| CLOCK_REALTIME_ALARM ABSTIME | 0.789 | 0.792 | +0.204 | 3/3 | 0 | unchanged |
| CLOCK_REALTIME_ALARM RELTIME | 0.608 | 0.693 | +0.226 | 2/3 | 0 | unchanged |
| CLOCK_BOOTTIME_ALARM ABSTIME | 0.983 | 0.616 | -0.175 | 3/3 | 0 | unchanged |
| CLOCK_BOOTTIME_ALARM RELTIME | 1.049 | 0.773 | -0.241 | 3/3 | 0 | unchanged |
| CLOCK_TAI ABSTIME | 0.510 | 0.525 | +0.015 | 2/3 | 0 | unchanged |
| CLOCK_TAI RELTIME | 0.701 | 0.529 | -0.231 | 3/3 | 0 | unchanged |

## How to interpret the result

A newly missed 40 ms limit or at least 2 ms extra delay counts as a slowdown. The reverse counts as an improvement. Only overlapping waits with supporting host RAW bounds from both inner and outer markers can vote. The adjusted clock rates must be within 1 ms per RAW second of 1,000 and each other.

At least 3 rounds are required. At least two thirds of all rounds must agree for each clock and mode. An isolated eligible slowdown or any newly missed deadline, even in an excluded pair, prevents a clean result for that case. This screen identifies repeatable changes under these conditions. It cannot establish which kernel change caused them.

Exclusions can overlap. host clock (3).

[Kernel hashes and case evidence](report.json)
