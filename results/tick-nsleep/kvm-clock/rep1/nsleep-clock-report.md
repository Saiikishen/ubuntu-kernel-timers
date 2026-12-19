# Nanosleep selftest results

Guest kernel `6.8.0-155-generic` with `kvm-clock` selected. Original selftest exit `1`. All measurements are milliseconds per sleep.

| Guest clock | TAP verdict | Group with highest original mean excess | Guest excess | WSL RAW excess | WSL MONOTONIC excess (est.) | Windows receipt excess | RAW minus MONOTONIC (est.) | Sampled tick (µs) |
|---|---|---|---:|---:|---:|---:|---:|---|
| CLOCK_REALTIME | FAIL | relative, 1000.000 ms request | 56.521 | 56.514 | -31.529 | 56.514 | 88.043 | 9167 |
| CLOCK_MONOTONIC | FAIL | relative, 1000.000 ms request | 64.538 | 64.530 | -24.181 | 64.528 | 88.711 | 9167 |
| CLOCK_MONOTONIC_RAW | SKIP | — | — | — | — | — | — | — |
| CLOCK_REALTIME_COARSE | SKIP | — | — | — | — | — | — | — |
| CLOCK_MONOTONIC_COARSE | SKIP | — | — | — | — | — | — | — |
| CLOCK_BOOTTIME | FAIL | relative, 1000.000 ms request | 50.564 | 50.554 | -36.992 | 50.553 | 87.546 | 9167 |
| CLOCK_REALTIME_ALARM | FAIL | relative, 1000.000 ms request | 60.117 | 60.105 | -28.237 | 60.112 | 88.342 | 9167 |
| CLOCK_BOOTTIME_ALARM | FAIL | absolute, 1000.000 ms request | 49.268 | 49.468 | -37.987 | 49.544 | 87.456 | 9167 |
| CLOCK_TAI | PASS | absolute, 1000.000 ms request | 27.081 | 27.348 | -58.265 | 27.470 | 85.612 | 9167 |

Of 4 failing relative groups, 4 still exceeded 40 ms when averaging only the individually timed guest sleep calls. The largest difference from the original failing relative mean was 0.346 ms. This removes directly observed marker and inter-call time from that mean.

## One-second sleeps by sampled WSL tick

Per-call medians across guest clocks and sleep modes, excluding support probes. A single tick requires matching observations immediately outside and at least two observations inside the call. These descriptive groups can contain different clock types and virtual timer programming intervals.

| Sampled tick (µs) | Sleeps | Guest excess (ms) | RAW excess (ms) | WSL MONOTONIC ms per RAW second |
|---|---:|---:|---:|---:|
| 9167 | 71 | 34.233 | 34.361 | 916.667 |
| 9803 | 7 | 14.329 | 14.452 | 980.331 |
| mixed | 2 | 54.667 | 54.824 | 948.564 |

The original selftest fails a clock when a ten-sleep mean exceeds 40 ms. It stops that clock at its first failing group. For relative sleeps the original measures one batch from start to finish, so the host interval runs from the first start marker to the tenth end marker. For absolute sleeps the host estimate averages ten separate start/end pairs. Markers enclose the sleep and its guest-side timestamp reads. Relative batching also includes marker overhead and work between calls. The per-sleep file records marker costs measured by the guest.

RAW comes from the synchronous host port writes. MONOTONIC uses interpolation between adjacent host clock samples. The difference between these clocks covers the whole marked interval. Establishing which portion affected a programmed timer requires separate timer-level evidence. Windows timestamps socket receipt, including forwarding and receiver scheduling. A missing Windows column indicates an incomplete or absent matching receipt stream. Tick values are samples over a group, in microseconds.

[Original TAP](nsleep-output.tap) · [All original trial groups and host comparisons](nsleep-clock-groups.tsv) · [Every marked call](nsleep-clock-samples.tsv)
