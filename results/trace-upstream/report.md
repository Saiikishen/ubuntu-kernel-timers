# Periodic timer trace and external clock comparison

One sample is a one-second relative periodic MONOTONIC timer expiration. Guest times use the kernel's exact timer deadline. WSL and Windows use their own elapsed time from the arm markers. All latencies below are milliseconds.

| Guest clock | Boot | Wakes | Guest handler median / max | WSL marker median / max | Windows receipt median / max | Guest at least 40 ms late | WSL marker entirely at least 40 ms late | Handler externally bounded below 40 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| kvm-clock | 1 | 5 | 72.969 / 91.174 | 73.136 / 91.312 | 73.169 / 91.376 | 4 | 4 | 1 |
| kvm-clock | 2 | 5 | 72.379 / 76.039 | 72.564 / 76.199 | 72.726 / 76.268 | 4 | 4 | 1 |
| kvm-clock | 3 | 5 | 90.405 / 91.246 | 90.530 / 91.376 | 90.952 / 91.490 | 3 | 3 | 2 |
| hpet | 1 | 5 | 0.836 / 1.095 | 1.065 / 145.685 | 1.182 / 145.609 | 0 | 2 | 3 |
| hpet | 2 | 5 | 0.621 / 0.716 | 273.580 / 360.720 | 273.601 / 360.750 | 0 | 5 | 0 |
| hpet | 3 | 5 | 0.333 / 0.654 | 273.655 / 455.243 | 273.786 / 455.324 | 0 | 5 | 0 |

### Guest stages

For each clocksource the table gives the median, maximum and number of matched observations for each stage. The callback tracepoint records expiry processing. The scheduler switch selects the task to run. The application timestamp is its first MONOTONIC read inside the handler. Ftrace's text timestamps have microsecond precision. An ambiguous scheduler join leaves the affected fields blank in the wake table.

| Guest clock | Deadline to expiry | Expiry to waking | Waking to runnable | Runnable to switch | Switch to handler | Already at least 40 ms late at expiry / late handlers |
|---|---:|---:|---:|---:|---:|---:|
| kvm-clock | 72.622 / 91.088 (n=15) | 0.033 / 0.070 (n=15) | 0.010 / 0.023 (n=15) | 0.037 / 0.150 (n=15) | 0.088 / 0.239 (n=15) | 11 / 11 |
| hpet | 0.205 / 0.494 (n=15) | 0.029 / 0.157 (n=15) | 0.025 / 0.086 (n=15) | 0.063 / 0.159 (n=15) | 0.200 / 0.607 (n=15) | 0 / 0 |

### Cadence in each clock domain

The intended interval is 1,000 ms. Each row shows the median spacing between adjacent observed wakes, plus the final wake's cumulative lateness relative to arming. The raw and QPC intervals use marker times. A series of slightly long intervals can accumulate a large endpoint displacement.

| Guest clock | Boot | Guest interval | WSL interval | Windows interval | Final guest lateness | Final WSL marker lateness | Final Windows receipt lateness |
|---|---:|---:|---:|---:|---:|---:|---:|
| kvm-clock | 1 | 977.186 | 977.200 | 977.204 | 1.373 | 1.639 | 1.632 |
| kvm-clock | 2 | 999.460 | 999.475 | 999.485 | 72.379 | 72.564 | 72.726 |
| kvm-clock | 3 | 999.711 | 999.702 | 999.849 | 90.405 | 90.530 | 90.952 |
| hpet | 1 | 1000.054 | 1026.780 | 1026.943 | 1.095 | 145.685 | 145.609 |
| hpet | 2 | 999.971 | 1076.512 | 1076.494 | 0.621 | 360.720 | 360.750 |
| hpet | 3 | 1000.095 | 1091.004 | 1090.925 | 0.540 | 455.243 | 455.324 |

### Transport checks

| Guest clock | Boot | WSL arm bracket | Max guest ping port cost | Max Windows vs WSL ping-gap difference | Grouped Windows ping / arm / wake markers | Max absolute Windows vs WSL wake difference |
|---|---:|---:|---:|---:|---:|---:|
| kvm-clock | 1 | 0.129 | 0.504 | 0.267 | 0 / 0 / 0 | 0.100 |
| kvm-clock | 2 | 0.124 | 0.377 | 0.220 | 0 / 0 / 0 | 0.276 |
| kvm-clock | 3 | 0.130 | 0.259 | 0.189 | 1 / 0 / 1 | 0.422 |
| hpet | 1 | 0.280 | 0.497 | 0.257 | 0 / 0 / 0 | 0.166 |
| hpet | 2 | 0.165 | 1.180 | 0.151 | 0 / 0 / 0 | 0.180 |
| hpet | 3 | 0.103 | 0.428 | 0.118 | 0 / 0 / 0 | 0.216 |

WSL CLOCK_MONOTONIC_RAW brackets the host QEMU marker write. Windows QPC timestamps receipt of that same byte. Each wake's external reference is its ordinal times one second after arming. The WSL range uses the full A/B arm bracket and the before/after write bracket for W. Its midpoint is used in the table. Windows uses the midpoint of arm-marker receipt times. A grouped byte shares its host receipt time with other bytes.

The high end of the WSL bracket also bounds elapsed time until handler entry from above. The arm event follows A and the handler enters before QEMU observes W. A bracket ending below 40 ms establishes that the handler met the external bound. The low end bounds only the marker observation. A stall between handler entry and QEMU handling the port output can increase this value. W follows one guest clock read. Windows adds transport and receiver scheduling. Ping measurements characterize sampled overhead and arrival jitter. These clocks are outside the guest but run on the same physical host.

The instrumented upstream target retains the original sleep(1) wait loop and CPU affinity. The original maximum uses its own start_time read. Each value below matched a reconstruction from the captured handler reads. The stage and external elapsed results above use the actual timer arm.

| Guest clock | Boot | Original maximum, ms | Early signal detected |
|---|---:|---:|---|
| kvm-clock | 1 | 91.178 | no |
| kvm-clock | 2 | 76.042 | no |
| kvm-clock | 3 | 91.251 | no |
| hpet | 1 | 1.151 | no |
| hpet | 2 | 0.745 | no |
| hpet | 3 | 0.671 | no |
