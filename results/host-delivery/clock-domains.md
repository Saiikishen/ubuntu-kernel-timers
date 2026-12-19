# Host clocks during the measured guest workload

Milliseconds per Windows QPC second across matched calibration markers. Each pre-run marker is paired with the same ordinal after the five signals.

| Trial | Pairs | WSL RAW estimate | WSL RAW bounds | WSL MONOTONIC estimate | WSL MONOTONIC bounds |
|---|---:|---:|---|---:|---|
| kvm-clock/rep1 | 16 | 999.984 | [998.743, 1001.130] | 916.652 | [894.086, 954.502] |
| programmed/rep1 | 16 | 1000.006 | [998.370, 1001.146] | 916.672 | [881.765, 942.730] |
| programmed/rep2 | 16 | 1000.013 | [997.205, 1002.167] | 977.310 | [941.374, 1003.956] |
| programmed/rep3 | 16 | 1000.004 | [998.674, 1001.131] | 916.671 | [879.694, 940.778] |

Estimates are medians of overlapping marker intervals. WSL RAW brackets each source-side write. MONOTONIC estimates interpolate adjacent sampled RAW/MONOTONIC pairs. Its wider bounds use only ordering between those samples. The ranges cover all source measurement bounds and Windows local-queue arrival bounds across matched pairs. The source write and Windows receipt are distinct events. Changes in forwarding time between markers can shift the comparison.

## Clock discipline during capture

The read-only adjtimex query returned tick length in microseconds and frequency in scaled ppm (65,536 units per ppm). The middle column shows consecutive samples between arm marker A and the final handler marker W, with times relative to A. A change can occur between consecutive observations. The outside columns show separate snapshots near the start and end of host ftrace collection.

| Trial | Before, tick / frequency | Observed during target, tick / frequency | After, tick / frequency |
|---|---|---|---|
| kvm-clock/rep1 | unavailable | sampling unavailable | unavailable |
| programmed/rep1 | 10000 / -241050 | sampling unavailable | 9167 / -2199712 |
| programmed/rep2 | 9167 / -2199712 | sampling unavailable | 9167 / -2199712 |
| programmed/rep3 | 9167 / -2199712 | 9167 / -2199712 at 6..4937 ms (46 samples) | 9167 / -2199712 |
