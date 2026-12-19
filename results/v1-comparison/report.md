# TimerLab 1.0.0 | run

**nsleep-lat FAIL** across 1 traced boot(s). 5 clock test(s) failed.

The table counts one-second sleep groups. A clock can run both relative and absolute groups. The test fails a group above 40 ms mean excess.

| Boot | Failed groups | Final timers linked | Unique injections | Verdicts reproduced | Max error |
| --- | ---: | ---: | ---: | ---: | ---: |
| [guest](guest/nsleep-countdown-report.md) | 5/7 | 70/70 | 65 | 7/7 | 0.584 ms |

[guest clock measurements](guest/nsleep-clock-report.md) on 6.8.0-155-generic with kvm-clock. WSL tick samples were 9167, 9212, 9270, 9274, 10000 microseconds.
Failing clocks were CLOCK_MONOTONIC, CLOCK_BOOTTIME, CLOCK_REALTIME_ALARM, CLOCK_BOOTTIME_ALARM, CLOCK_TAI. Across all sleep lengths, WSL RAW and Windows both exceeded 40 ms for 5 of 5 failing groups.

Reconstruction uses the matched host timer deadlines and measured guest overhead. Only complete groups enter the agreement and error columns. Windows receipt times include transport delay. Agreement alone cannot identify the cause.

The [WSL trace](discipline/tick-writes.tsv) recorded 31 tick writes. Observed writers were chronyd.

## Host clocks

Host boot IDs match.

Hyper-V fell inside 1181/1181 Windows time brackets. The sampler detected 3 wall-clock steps. The [kernel trace](clocks/joined-steps.tsv) recorded 3 successful time injections.
3 injections matched NTP packets.

Zero events describe only the observation window. Missing observers provide no evidence about clock changes.

[Stock and custom kernels](comparison.md)
