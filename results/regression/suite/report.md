# TimerLab 1.1.0.dev0 | Selftest program outcomes

**NO_REGRESSION**

Stock `6.8.0-155-generic` compared with custom `6.8.12-timerlab`.

Across 9 timer programs, 0 regressed, 0 improved, 9 stayed the same, 0 lost coverage and 0 changed in other ways.

| Program | Stock | Custom | Finding |
| --- | --- | --- | --- |
| `posix_timers` | PASS | PASS | unchanged |
| `nanosleep` | PASS | PASS | unchanged |
| `nsleep-lat` | FAIL | FAIL | unchanged |
| `set-timer-lat` | FAIL | FAIL | unchanged |
| `mqueue-lat` | PASS | PASS | unchanged |
| `inconsistency-check` | PASS | PASS | unchanged |
| `raw_skew` | PASS | PASS | unchanged |
| `threadtest` | PASS | PASS | unchanged |
| `rtcpie` | PASS | PASS | unchanged |

A new failure after a pass or a timeout after a pass or failure counts as a regression. New skips and expected failures reduce coverage. A failure shared by both kernels remains visible as unchanged. These are single-boot program outcomes. Host timing can affect the results.

### One-shot detail within `set-timer-lat`

Stock missed 1/12 and custom missed 12/12 at the 40 ms threshold. These individual waits have no effect on the program comparison.

Newly late (11) — `CLOCK_REALTIME ABSTIME`, `CLOCK_REALTIME RELTIME`, `CLOCK_MONOTONIC ABSTIME`, `CLOCK_MONOTONIC RELTIME`, `CLOCK_BOOTTIME ABSTIME`, `CLOCK_REALTIME_ALARM ABSTIME`, `CLOCK_REALTIME_ALARM RELTIME`, `CLOCK_BOOTTIME_ALARM ABSTIME`, `CLOCK_BOOTTIME_ALARM RELTIME`, `CLOCK_TAI ABSTIME`, `CLOCK_TAI RELTIME`

Recovered (0)

[Kernel hashes and case evidence](report.json)
