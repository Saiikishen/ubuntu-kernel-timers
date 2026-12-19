# Idle tick control

Both boots used the same stock kernel, image, test executable and QEMU settings. The only change in the boot command was `nohz=off`. Neither arm enabled guest or KVM event tracing. Both recorded each nanosleep on the same host clock.

| Guest clock | Default relative mean excess (ms) | Periodic relative mean excess (ms) | Default clock verdict | Periodic clock verdict |
|---|---:|---:|---|---|
| CLOCK_REALTIME | 33.113 | 0.385 | FAIL | PASS |
| CLOCK_MONOTONIC | 54.067 | 0.423 | FAIL | PASS |
| CLOCK_BOOTTIME | 62.347 | 0.443 | FAIL | PASS |
| CLOCK_REALTIME_ALARM | 75.829 | 0.339 | FAIL | PASS |
| CLOCK_BOOTTIME_ALARM | 61.298 | 0.414 | FAIL | PASS |
| CLOCK_TAI | 64.226 | 0.542 | FAIL | PASS |

Each mean covers the ten relative one-second calls. The clock verdict also covers the absolute cases reached by the original test.

| Guest idle tick | Local timer IRQs on both vCPUs | Test duration (RAW s) | Local timer IRQs/s | WSL MONO ms per RAW s | Samples at 9,167 µs / all tick samples |
|---|---:|---:|---:|---:|---:|
| Default | 1,408 | 82.10 | 17.1 | 917.961 | 737 / 750 |
| Periodic | 255,440 | 127.42 | 2004.8 | 919.928 | 1116 / 1166 |

A clock that fails the relative group skips the same-length absolute group, so total run durations can differ. IRQ rates use the port-bracketed test duration. These are separate boots under naturally varying host clock settings.
