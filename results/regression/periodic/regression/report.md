# TimerLab 1.1.0.dev0 | One-shot latency

**INCONCLUSIVE**

- Baseline `6.8.0-155-generic`
- Candidate `6.8.12-timerlab`

Across 3 paired rounds, the baseline guest reported **0/36** missed deadlines and the candidate guest reported **0/36**. 0 newly late, 0 recovered.

Of 12 clock and mode combinations, 0 regressed, 0 improved, 0 stayed the same and 12 were inconclusive.

Host wsl (6.6.87.2-microsoft-standard-WSL2), periodic guest ticks. 0/36 paired waits met the evidence requirements.

## Per-clock results

Medians include every round. The delta is the median of the differences within each pair (candidate minus baseline). Positive values mean the candidate guest reported more delay.

| Clock and mode | Baseline ms | Candidate ms | Delta ms | Eligible rounds | Slowdown votes | Finding |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| CLOCK_REALTIME ABSTIME | 0.251 | 0.161 | -0.062 | 0/3 | 0 | inconclusive |
| CLOCK_REALTIME RELTIME | 0.221 | 0.150 | -0.043 | 0/3 | 0 | inconclusive |
| CLOCK_MONOTONIC ABSTIME | 0.225 | 0.128 | -0.097 | 0/3 | 0 | inconclusive |
| CLOCK_MONOTONIC RELTIME | 0.168 | 0.148 | -0.004 | 0/3 | 0 | inconclusive |
| CLOCK_BOOTTIME ABSTIME | 0.183 | 0.139 | -0.038 | 0/3 | 0 | inconclusive |
| CLOCK_BOOTTIME RELTIME | 0.198 | 0.127 | -0.117 | 0/3 | 0 | inconclusive |
| CLOCK_REALTIME_ALARM ABSTIME | 0.204 | 0.190 | -0.037 | 0/3 | 0 | inconclusive |
| CLOCK_REALTIME_ALARM RELTIME | 0.337 | 0.177 | -0.186 | 0/3 | 0 | inconclusive |
| CLOCK_BOOTTIME_ALARM ABSTIME | 0.200 | 0.158 | -0.001 | 0/3 | 0 | inconclusive |
| CLOCK_BOOTTIME_ALARM RELTIME | 0.366 | 0.147 | -0.219 | 0/3 | 0 | inconclusive |
| CLOCK_TAI ABSTIME | 0.189 | 0.241 | +0.031 | 0/3 | 0 | inconclusive |
| CLOCK_TAI RELTIME | 0.253 | 0.153 | -0.100 | 0/3 | 0 | inconclusive |

## How to interpret the result

A newly missed 40 ms limit or at least 2 ms extra delay counts as a slowdown. The reverse counts as an improvement. Only overlapping waits with supporting host RAW bounds from both inner and outer markers can vote. The adjusted clock rates must be within 1 ms per RAW second of 1,000 and each other.

At least 3 rounds are required. At least two thirds of all rounds must agree for each clock and mode. An isolated eligible slowdown or any newly missed deadline, even in an excluded pair, prevents a clean result for that case. This screen identifies repeatable changes under these conditions. It cannot establish which kernel change caused them.

Exclusions can overlap. host clock (28), missing inner markers (36), rate mismatch (5).

[Kernel hashes and case evidence](report.json)
