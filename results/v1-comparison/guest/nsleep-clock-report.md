# Nanosleep selftest results

Guest kernel `6.8.0-155-generic` with `kvm-clock` selected. Original selftest exit `1`. All measurements are milliseconds per sleep.

| Guest clock | TAP verdict | Group with highest original mean excess | Guest excess | WSL RAW excess | WSL MONOTONIC excess (est.) | Windows receipt excess | RAW minus MONOTONIC (est.) | Sampled tick (µs) |
|---|---|---|---:|---:|---:|---:|---:|---|
| CLOCK_REALTIME | PASS | absolute, 1000.000 ms request | 37.699 | 37.859 | -48.630 | 37.933 | 86.488 | 9167 |
| CLOCK_MONOTONIC | FAIL | relative, 1000.000 ms request | 47.752 | 47.704 | -20.430 | 47.741 | 68.134 | 9167,9212,10000 |
| CLOCK_MONOTONIC_RAW | SKIP | — | — | — | — | — | — | — |
| CLOCK_REALTIME_COARSE | SKIP | — | — | — | — | — | — | — |
| CLOCK_MONOTONIC_COARSE | SKIP | — | — | — | — | — | — | — |
| CLOCK_BOOTTIME | FAIL | relative, 1000.000 ms request | 51.186 | 51.149 | -36.447 | 51.177 | 87.596 | 9167 |
| CLOCK_REALTIME_ALARM | FAIL | relative, 1000.000 ms request | 54.108 | 54.072 | -33.767 | 54.108 | 87.839 | 9167 |
| CLOCK_BOOTTIME_ALARM | FAIL | relative, 1000.000 ms request | 49.555 | 49.540 | -21.196 | 49.550 | 70.735 | 9167,9270,10000 |
| CLOCK_TAI | FAIL | relative, 1000.000 ms request | 57.419 | 57.402 | -30.715 | 57.420 | 88.117 | 9167 |

Of 5 failing relative groups, 5 still exceeded 40 ms when averaging only the individually timed guest sleep calls. The largest difference from the original failing relative mean was 0.407 ms. This removes directly observed marker and inter-call time from that mean.

## One-second sleeps by sampled WSL tick

Per-call medians across guest clocks and sleep modes, excluding support probes. A single tick requires matching observations immediately outside and at least two observations inside the call. These descriptive groups can contain different clock types and virtual timer programming intervals.

| Sampled tick (µs) | Sleeps | Guest excess (ms) | RAW excess (ms) | WSL MONOTONIC ms per RAW second |
|---|---:|---:|---:|---:|
| 9167 | 52 | 39.794 | 39.973 | 916.667 |
| 9212 | 7 | 85.671 | 85.786 | 921.151 |
| 9270 | 7 | 53.680 | 53.814 | 927.000 |
| mixed | 4 | 3.540 | 3.684 | 981.811 |

The original selftest fails a clock when a ten-sleep mean exceeds 40 ms. It stops that clock at its first failing group. For relative sleeps the original measures one batch from start to finish, so the host interval runs from the first start marker to the tenth end marker. For absolute sleeps the host estimate averages ten separate start/end pairs. Markers enclose the sleep and its guest-side timestamp reads. Relative batching also includes marker overhead and work between calls. The per-sleep file records marker costs measured by the guest.

RAW comes from the synchronous host port writes. MONOTONIC uses interpolation between adjacent host clock samples. The difference between these clocks covers the whole marked interval. Establishing which portion affected a programmed timer requires separate timer-level evidence. Windows timestamps socket receipt, including forwarding and receiver scheduling. A missing Windows column indicates an incomplete or absent matching receipt stream. Tick values are samples over a group, in microseconds.

[Original TAP](nsleep-output.tap) · [All original trial groups and host comparisons](nsleep-clock-groups.tsv) · [Every marked call](nsleep-clock-samples.tsv)
