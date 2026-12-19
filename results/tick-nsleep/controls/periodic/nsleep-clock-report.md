# Nanosleep selftest results

Guest kernel `6.8.0-155-generic` with `kvm-clock` selected. Original selftest exit `0`. All measurements are milliseconds per sleep.

| Guest clock | TAP verdict | Group with highest original mean excess | Guest excess | WSL RAW excess | WSL MONOTONIC excess (est.) | Windows receipt excess | RAW minus MONOTONIC (est.) | Sampled tick (µs) |
|---|---|---|---:|---:|---:|---:|---:|---|
| CLOCK_REALTIME | PASS | relative, 10.000 ms request | 0.415 | 0.408 | -0.459 | 0.415 | 0.867 | 9167 |
| CLOCK_MONOTONIC | PASS | relative, 1000.000 ms request | 0.423 | 0.416 | -82.952 | 0.427 | 83.368 | 9167 |
| CLOCK_MONOTONIC_RAW | SKIP | — | — | — | — | — | — | — |
| CLOCK_REALTIME_COARSE | SKIP | — | — | — | — | — | — | — |
| CLOCK_MONOTONIC_COARSE | SKIP | — | — | — | — | — | — | — |
| CLOCK_BOOTTIME | PASS | relative, 1000.000 ms request | 0.443 | 0.433 | -82.937 | 0.441 | 83.369 | 9167 |
| CLOCK_REALTIME_ALARM | PASS | relative, 10.000 ms request | 0.339 | 0.333 | -0.528 | 0.346 | 0.861 | 9167 |
| CLOCK_BOOTTIME_ALARM | PASS | relative, 1000.000 ms request | 0.414 | 0.403 | -82.964 | 0.411 | 83.367 | 9167 |
| CLOCK_TAI | PASS | relative, 1000.000 ms request | 0.542 | 0.533 | -82.845 | 0.541 | 83.378 | 9167 |

## One-second sleeps by sampled WSL tick

Per-call medians across guest clocks and sleep modes, excluding support probes. A single tick requires matching observations immediately outside and at least two observations inside the call. These descriptive groups can contain different clock types and virtual timer programming intervals.

| Sampled tick (µs) | Sleeps | Guest excess (ms) | RAW excess (ms) | WSL MONOTONIC ms per RAW second |
|---|---:|---:|---:|---:|
| 10000 | 2 | 0.095 | 0.254 | 1000.000 |
| 9167 | 112 | 0.144 | 0.294 | 916.667 |
| mixed | 6 | 0.114 | 0.257 | 957.767 |

The original selftest fails a clock when a ten-sleep mean exceeds 40 ms. It stops that clock at its first failing group. For relative sleeps the original measures one batch from start to finish, so the host interval runs from the first start marker to the tenth end marker. For absolute sleeps the host estimate averages ten separate start/end pairs. Markers enclose the sleep and its guest-side timestamp reads. Relative batching also includes marker overhead and work between calls. The per-sleep file records marker costs measured by the guest.

RAW comes from the synchronous host port writes. MONOTONIC uses interpolation between adjacent host clock samples. The difference between these clocks covers the whole marked interval. Establishing which portion affected a programmed timer requires separate timer-level evidence. Windows timestamps socket receipt, including forwarding and receiver scheduling. A missing Windows column indicates an incomplete or absent matching receipt stream. Tick values are samples over a group, in microseconds.

[Original TAP](nsleep-output.tap) · [All original trial groups and host comparisons](nsleep-clock-groups.tsv) · [Every marked call](nsleep-clock-samples.tsv)
