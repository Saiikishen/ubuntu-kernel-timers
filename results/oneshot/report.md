# TimerLab 1.1.0.dev0 | One-shot timers

**FAIL** across the included one-shot checks. 60/168 marked timers reached the 40 ms limit in 7 paired runs. Periodic timer cases in the same program are excluded.

[Explore individual timers](report.html) | [Cases](cases.tsv) | [Boots](boots.tsv) | [Matched clocks](matched.tsv) | [Per-case diagnoses](report.json)

| Guest ticks | Kernel | Failed | Median delay | Worst delay | Median traced countdown |
| --- | --- | ---: | ---: | ---: | ---: |
| Default | Stock | 1/60 | 29.079 ms | 40.586 ms | 317.44 ms |
| Default | Custom | 59/60 | 89.889 ms | 90.513 ms | 986.12 ms |
| Periodic during idle | Stock | 0/24 | 0.114 ms | 0.259 ms | Unavailable |
| Periodic during idle | Custom | 0/24 | 0.085 ms | 0.308 ms | Unavailable |

## What the host measurements support

Host RAW bounds corroborated 108/168 guest verdicts. 50/84 outer marker intervals overlapped in time. A matching clock and mode alone do not guarantee simultaneous measurements.

168 legacy measurements have only outer markers. An upper bound below 40 ms can support a pass. A long outer interval can include vCPU preemption outside the guest clock reads and cannot establish a miss.

The host trace identified a unique timer candidate for 90/96 traced cases. The countdown column includes only those candidates.

Of 60 failures, 0 also crossed the limit on the RAW lower bound. The evidence supports host clock stretch in 0. Attribution remains inconclusive for 60.

In 23/47 late cases with a candidate timer, subtracting estimated stretch produced a negative residual in the measured or modeled delay. Such estimates cannot support attribution.

## Separate stock activity trace

[1/12 failures](activity/oneshot-activity.tsv) with 113 earlier local timer interrupts across the measured waits.

## Original-binary controls

These boots ran without COM2 timing markers and are excluded from the paired chart. [Native observations](native/native-cases.tsv)

| Pair | Mode | Guest | Failed | Same-CPU power callbacks (windows) |
| --- | --- | --- | ---: | ---: |
| 01 | original | baseline | 0/12 | Unobserved |
| 01 | original | custom | 12/12 | Unobserved |
| 02 | observe | baseline | 1/12 | 11 |
| 02 | observe | custom | 12/12 | Unobserved |
| 03 | awake | baseline | 5/12 | 0 |
| 03 | awake | custom | 12/12 | Unobserved |
| 04 | quiet | baseline | 4/12 | 0 |
| 04 | quiet | custom | 12/12 | Unobserved |
