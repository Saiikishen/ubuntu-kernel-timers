# Periodic timer trace and external clock comparison

One sample is a one-second relative periodic MONOTONIC timer expiration. Guest times use the kernel's exact timer deadline. WSL and Windows use their own elapsed time from the arm markers. All latencies below are milliseconds.

| Guest clock | Boot | Wakes | Guest handler median / max | WSL marker median / max | Windows receipt median / max | Guest at least 40 ms late | WSL marker entirely at least 40 ms late | Handler externally bounded below 40 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| kvm-clock | 1 | 15 | 25.067 / 90.563 | 25.307 / 90.740 | 25.432 / 90.812 | 4 | 4 | 11 |
| kvm-clock | 2 | 15 | 65.778 / 88.524 | 65.999 / 88.723 | 66.061 / 88.742 | 8 | 8 | 7 |
| kvm-clock | 3 | 15 | 24.781 / 88.855 | 24.951 / 89.061 | 25.129 / 89.135 | 3 | 3 | 12 |
| hpet | 1 | 15 | 0.567 / 1.099 | 727.857 / 1364.392 | 727.971 / 1364.672 | 0 | 15 | 0 |
| hpet | 2 | 15 | 0.477 / 1.097 | 551.999 / 1188.044 | 552.084 / 1188.085 | 0 | 13 | 2 |
| hpet | 3 | 15 | 0.628 / 0.790 | 728.133 / 1364.309 | 727.625 / 1363.809 | 0 | 15 | 0 |

### Guest stages

For each clocksource the table gives the median, maximum and number of matched observations for each stage. The callback tracepoint records expiry processing. The scheduler switch selects the task to run. The application timestamp is its first MONOTONIC read inside the handler. Ftrace's text timestamps have microsecond precision. An ambiguous scheduler join leaves the affected fields blank in the wake table.

| Guest clock | Deadline to expiry | Expiry to waking | Waking to runnable | Runnable to switch | Switch to handler | Already at least 40 ms late at expiry / late handlers |
|---|---:|---:|---:|---:|---:|---:|
| kvm-clock | 29.875 / 90.242 (n=45) | 0.026 / 0.136 (n=45) | 0.010 / 0.084 (n=45) | 0.055 / 0.125 (n=45) | 0.081 / 0.710 (n=45) | 15 / 15 |
| hpet | 0.193 / 0.481 (n=45) | 0.032 / 0.112 (n=45) | 0.022 / 0.074 (n=45) | 0.123 / 0.802 (n=45) | 0.134 / 0.694 (n=45) | 0 / 0 |

### Cadence in each clock domain

The intended interval is 1,000 ms. Each row shows the median spacing between adjacent observed wakes, plus the final wake's cumulative lateness relative to arming. The raw and QPC intervals use marker times. A series of slightly long intervals can accumulate a large endpoint displacement.

| Guest clock | Boot | Guest interval | WSL interval | Windows interval | Final guest lateness | Final WSL marker lateness | Final Windows receipt lateness |
|---|---:|---:|---:|---:|---:|---:|---:|
| kvm-clock | 1 | 996.066 | 996.062 | 996.173 | 22.878 | 23.043 | 23.070 |
| kvm-clock | 2 | 1001.342 | 1001.401 | 1001.316 | 31.846 | 32.007 | 32.110 |
| kvm-clock | 3 | 994.902 | 994.901 | 994.774 | 22.297 | 22.481 | 22.640 |
| hpet | 1 | 999.942 | 1090.834 | 1090.879 | 0.547 | 1364.392 | 1364.672 |
| hpet | 2 | 1000.100 | 1090.842 | 1090.825 | 0.301 | 1188.044 | 1188.085 |
| hpet | 3 | 999.976 | 1090.910 | 1090.877 | 0.508 | 1364.309 | 1363.809 |

### Transport checks

| Guest clock | Boot | WSL arm bracket | Max guest ping port cost | Max Windows vs WSL ping-gap difference | Grouped Windows ping / arm / wake markers | Max absolute Windows vs WSL wake difference |
|---|---:|---:|---:|---:|---:|---:|
| kvm-clock | 1 | 0.112 | 0.573 | 0.313 | 0 / 2 / 0 | 0.189 |
| kvm-clock | 2 | 0.170 | 0.522 | 0.215 | 0 / 0 / 0 | 0.178 |
| kvm-clock | 3 | 0.099 | 0.599 | 0.339 | 0 / 2 / 0 | 0.211 |
| hpet | 1 | 0.174 | 0.742 | 0.438 | 0 / 2 / 0 | 0.486 |
| hpet | 2 | 0.487 | 0.729 | 0.244 | 0 / 0 / 0 | 0.217 |
| hpet | 3 | 0.578 | 0.699 | 0.360 | 0 / 0 / 0 | 34.379 |

WSL CLOCK_MONOTONIC_RAW brackets the host QEMU marker write. Windows QPC timestamps receipt of that same byte. Each wake's external reference is its ordinal times one second after arming. The WSL range uses the full A/B arm bracket and the before/after write bracket for W. Its midpoint is used in the table. Windows uses the midpoint of arm-marker receipt times. A grouped byte shares its host receipt time with other bytes.

The high end of the WSL bracket also bounds elapsed time until handler entry from above. The arm event follows A and the handler enters before QEMU observes W. A bracket ending below 40 ms establishes that the handler met the external bound. The low end bounds only the marker observation. A stall between handler entry and QEMU handling the port output can increase this value. W follows one guest clock read. Windows adds transport and receiver scheduling. Ping measurements characterize sampled overhead and arrival jitter. These clocks are outside the guest but run on the same physical host.

The single-threaded probe pins itself to one vCPU. It uses a signal handler and waits in sigsuspend. The original selftest uses a different wait loop.
