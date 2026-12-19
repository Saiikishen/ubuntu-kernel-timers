# Nanosleep selftest results

Guest kernel `6.8.0-155-generic` with `kvm-clock` selected. Original selftest exit `1`. All measurements are milliseconds per sleep.

| Guest clock | TAP verdict | Group with highest original mean excess | Guest excess | WSL RAW excess | WSL MONOTONIC excess (est.) | Windows receipt excess | RAW minus MONOTONIC (est.) | Sampled tick (µs) |
|---|---|---|---:|---:|---:|---:|---:|---|
| CLOCK_REALTIME | PASS | absolute, 1000.000 ms request | 29.486 | 29.657 | -53.491 | 29.720 | 83.147 | 9167,10255 |
| CLOCK_MONOTONIC | PASS | absolute, 1000.000 ms request | 32.589 | 32.820 | -53.248 | 32.943 | 86.068 | 9167 |
| CLOCK_MONOTONIC_RAW | SKIP | — | — | — | — | — | — | — |
| CLOCK_REALTIME_COARSE | SKIP | — | — | — | — | — | — | — |
| CLOCK_MONOTONIC_COARSE | SKIP | — | — | — | — | — | — | — |
| CLOCK_BOOTTIME | FAIL | absolute, 1000.000 ms request | 43.652 | 43.818 | -30.135 | 43.883 | 73.953 | 9167,10000 |
| CLOCK_REALTIME_ALARM | PASS | relative, 1000.000 ms request | 27.726 | 27.716 | -57.928 | 27.723 | 85.643 | 9167 |
| CLOCK_BOOTTIME_ALARM | PASS | absolute, 1000.000 ms request | 33.574 | 33.736 | -52.409 | 33.801 | 86.145 | 9167 |
| CLOCK_TAI | FAIL | relative, 1000.000 ms request | 69.758 | 69.750 | -19.396 | 69.759 | 89.146 | 9167 |

Of 1 failing relative groups, 1 still exceeded 40 ms when averaging only the individually timed guest sleep calls. The largest difference from the original failing relative mean was 0.297 ms. This removes directly observed marker and inter-call time from that mean.

## One-second sleeps by sampled WSL tick

Per-call medians across guest clocks and sleep modes, excluding support probes. A single tick requires matching observations immediately outside and at least two observations inside the call. These descriptive groups can contain different clock types and virtual timer programming intervals.

| Sampled tick (µs) | Sleeps | Guest excess (ms) | RAW excess (ms) | WSL MONOTONIC ms per RAW second |
|---|---:|---:|---:|---:|
| 10000 | 4 | 0.265 | 0.418 | 1000.000 |
| 9167 | 99 | 26.992 | 27.116 | 916.667 |
| mixed | 7 | 9.297 | 9.461 | 937.805 |

The original selftest fails a clock when a ten-sleep mean exceeds 40 ms. It stops that clock at its first failing group. For relative sleeps the original measures one batch from start to finish, so the host interval runs from the first start marker to the tenth end marker. For absolute sleeps the host estimate averages ten separate start/end pairs. Markers enclose the sleep and its guest-side timestamp reads. Relative batching also includes marker overhead and work between calls. The per-sleep file records marker costs measured by the guest.

RAW comes from the synchronous host port writes. MONOTONIC uses interpolation between adjacent host clock samples. The difference between these clocks covers the whole marked interval. Establishing which portion affected a programmed timer requires separate timer-level evidence. Windows timestamps socket receipt, including forwarding and receiver scheduling. A missing Windows column indicates an incomplete or absent matching receipt stream. Tick values are samples over a group, in microseconds.

[Original TAP](nsleep-output.tap) · [All original trial groups and host comparisons](nsleep-clock-groups.tsv) · [Every marked call](nsleep-clock-samples.tsv)
