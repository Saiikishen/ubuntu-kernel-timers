# Periodic timer trace and external clock comparison

One sample is a one-second relative periodic MONOTONIC timer expiration. Guest times use the kernel's exact timer deadline. WSL and Windows use their own elapsed time from the arm markers. All latencies below are milliseconds.

| Guest clock | Boot | Wakes | Guest handler median / max | WSL marker median / max | Windows receipt median / max | Guest at least 40 ms late | WSL marker entirely at least 40 ms late | Handler externally bounded below 40 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| kvm-clock | 1 | 15 | 1.623 / 34.155 | 1.878 / 34.409 | 1.866 / 34.904 | 0 | 0 | 15 |
| kvm-clock | 2 | 15 | 17.096 / 91.112 | 17.278 / 91.276 | 17.297 / 91.533 | 2 | 2 | 13 |
| kvm-clock | 3 | 15 | 68.646 / 90.793 | 69.017 / 91.112 | 68.811 / 90.867 | 9 | 9 | 6 |
| hpet | 1 | 15 | 0.853 / 1.775 | 728.248 / 1364.566 | 728.344 / 1364.799 | 0 | 15 | 0 |
| hpet | 2 | 15 | 0.793 / 1.984 | 257.959 / 894.017 | 257.904 / 893.862 | 0 | 10 | 5 |
| hpet | 3 | 15 | 0.717 / 1.705 | 728.834 / 1364.566 | 728.900 / 1364.768 | 0 | 15 | 0 |

### Guest stages

For each clocksource the table gives the median, maximum and number of matched observations for each stage. The callback tracepoint records expiry processing. The scheduler switch selects the task to run. The application timestamp is its first MONOTONIC read inside the handler. Ftrace's text timestamps have microsecond precision. An ambiguous scheduler join leaves the affected fields blank in the wake table.

| Guest clock | Deadline to expiry | Expiry to waking | Waking to runnable | Runnable to switch | Switch to handler | Already at least 40 ms late at expiry / late handlers |
|---|---:|---:|---:|---:|---:|---:|
| kvm-clock | 14.443 / 90.858 (n=45) | 0.064 / 0.298 (n=45) | 0.056 / 0.087 (n=45) | 0.059 / 0.152 (n=45) | 0.159 / 0.654 (n=45) | 11 / 11 |
| hpet | 0.244 / 0.790 (n=45) | 0.065 / 0.173 (n=45) | 0.031 / 0.149 (n=45) | 0.135 / 0.461 (n=45) | 0.221 / 0.694 (n=45) | 0 / 0 |

### Cadence in each clock domain

The intended interval is 1,000 ms. Each row shows the median spacing between adjacent observed wakes, plus the final wake's cumulative lateness relative to arming. The raw and QPC intervals use marker times. A series of slightly long intervals can accumulate a large endpoint displacement.

| Guest clock | Boot | Guest interval | WSL interval | Windows interval | Final guest lateness | Final WSL marker lateness | Final Windows receipt lateness |
|---|---:|---:|---:|---:|---:|---:|---:|
| kvm-clock | 1 | 1000.279 | 1000.288 | 1000.257 | 34.155 | 34.409 | 34.904 |
| kvm-clock | 2 | 997.047 | 997.052 | 996.975 | 19.337 | 19.499 | 19.555 |
| kvm-clock | 3 | 997.366 | 997.355 | 997.352 | 21.682 | 22.048 | 21.827 |
| hpet | 1 | 1000.016 | 1090.912 | 1090.919 | 0.666 | 1364.566 | 1364.799 |
| hpet | 2 | 999.956 | 1090.570 | 1090.367 | 0.702 | 894.017 | 893.862 |
| hpet | 3 | 1000.029 | 1090.972 | 1090.973 | 0.714 | 1364.566 | 1364.768 |

### Transport checks

| Guest clock | Boot | WSL arm bracket | Max guest ping port cost | Max Windows vs WSL ping-gap difference | Grouped Windows ping / arm / wake markers | Max absolute Windows vs WSL wake difference |
|---|---:|---:|---:|---:|---:|---:|
| kvm-clock | 1 | 0.122 | 0.741 | 0.317 | 1 / 0 / 1 | 0.495 |
| kvm-clock | 2 | 0.119 | 0.347 | 0.496 | 0 / 0 / 0 | 0.680 |
| kvm-clock | 3 | 0.259 | 0.694 | 0.565 | 0 / 2 / 0 | 0.398 |
| hpet | 1 | 0.331 | 0.702 | 0.288 | 0 / 0 / 0 | 33.487 |
| hpet | 2 | 0.736 | 0.767 | 0.153 | 0 / 0 / 0 | 0.259 |
| hpet | 3 | 0.442 | 0.393 | 0.371 | 0 / 0 / 0 | 0.434 |

WSL CLOCK_MONOTONIC_RAW brackets the host QEMU marker write. Windows QPC timestamps receipt of that same byte. Each wake's external reference is its ordinal times one second after arming. The WSL range uses the full A/B arm bracket and the before/after write bracket for W. Its midpoint is used in the table. Windows uses the midpoint of arm-marker receipt times. A grouped byte shares its host receipt time with other bytes.

The high end of the WSL bracket also bounds elapsed time until handler entry from above. The arm event follows A and the handler enters before QEMU observes W. A bracket ending below 40 ms establishes that the handler met the external bound. The low end bounds only the marker observation. A stall between handler entry and QEMU handling the port output can increase this value. W follows one guest clock read. Windows adds transport and receiver scheduling. Ping measurements characterize sampled overhead and arrival jitter. These clocks are outside the guest but run on the same physical host.

The single-threaded probe pins itself to one vCPU. It uses a signal handler and waits in sigsuspend. The original selftest uses a different wait loop.
