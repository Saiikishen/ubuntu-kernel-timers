# TimerLab 1.0.0 | analyze

**nsleep-lat FAIL** across 1 traced boot(s). 6 clock test(s) failed.

The table counts one-second sleep groups. A clock can run both relative and absolute groups. The test fails a group above 40 ms mean excess.

| Boot | Failed groups | Final timers linked | Unique injections | Verdicts reproduced | Max error |
| --- | ---: | ---: | ---: | ---: | ---: |
| [guest](guest/nsleep-countdown-report.md) | 6/9 | 90/90 | 86 | 9/9 | 1.573 ms |

[guest clock measurements](guest/nsleep-clock-report.md) on 6.8.0-155-generic with kvm-clock. WSL tick samples were 9167, 9897, 10000 microseconds.
Failing clocks were CLOCK_REALTIME, CLOCK_MONOTONIC, CLOCK_BOOTTIME, CLOCK_REALTIME_ALARM, CLOCK_BOOTTIME_ALARM, CLOCK_TAI. Across all sleep lengths, WSL RAW and Windows both exceeded 40 ms for 6 of 6 failing groups.

Reconstruction uses the matched host timer deadlines and measured guest overhead. Only complete groups enter the agreement and error columns. Windows receipt times include transport delay. Agreement alone cannot identify the cause.

The [WSL trace](discipline/tick-writes.tsv) recorded 35 tick writes. Observed writers were chronyd.

## Host clocks

Host boot IDs match.

Hyper-V fell inside 1444/1444 Windows time brackets. The sampler detected 4 wall-clock steps. The [kernel trace](clocks/joined-steps.tsv) recorded 4 successful time injections.
4 injections matched NTP packets.

Zero events describe only the observation window. Missing observers provide no evidence about clock changes.
