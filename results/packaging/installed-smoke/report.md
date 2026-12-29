# TimerLab 1.1.0.dev0 | Timer delays under load

**PASS** · 0 of 48 one-second waits were at least 40 ms late across 4 guest boots.

Host `6.6.87.2-microsoft-standard-WSL2` (wsl, `tsc`). Guest tick setting `default`.

- Stock kernel `6.8.0-155-generic`
- Custom kernel `6.8.12-timerlab`

## Guest delay beyond one second

| Kernel | Load | Misses | Median ms | P95 ms | Worst ms | RAW median bounds ms | RAW agrees | Host rate |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Stock | Idle | 0/12 | 0.762 | 2.246 | 2.246 | 1.145 to 1.185 | 12/12 | 999.117 |
| Stock | CPU | 0/12 | 0.188 | 1.950 | 1.950 | 0.566 to 0.588 | 12/12 | 1000.166 |
| Custom | Idle | 0/12 | 1.031 | 4.636 | 4.636 | 1.189 to 1.215 | 12/12 | 998.835 |
| Custom | CPU | 0/12 | 0.171 | 3.725 | 3.725 | 0.318 to 0.339 | 12/12 | 1000.169 |

The table pools all rounds. P95 uses nearest rank. RAW median bounds measure the longer interval between markers, including their overhead. RAW agreement counts guest verdicts confirmed by the host marker bounds. Host rate is median MONOTONIC milliseconds per RAW second.

## Matched change from idle

Each difference is the loaded delay minus the idle delay for the same kernel, round, clock and mode. Positive values mean a later wakeup. The table takes the median of those differences.

| Kernel | Load | Median change ms | New misses | Recovered | Eligible pairs | Eligible median change ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Stock | CPU | -0.431 | 0 | 0 | 10/12 | -0.431 |
| Custom | CPU | -0.658 | 0 | 0 | 9/12 | -1.102 |

Eligible pairs have RAW agreement on both deadline verdicts and host rates within 5 ms per RAW second of 1,000 and each other. Idle and loaded waits ran in different boots. Clock adjustments, scheduling and changes in guest idle time can affect the differences. The JSON includes host marker bounds on each change. Marker overhead can exceed small differences in guest delay, even when both intervals pass the 40 ms check.

## Individual boots

| Round | Kernel | Load | Misses | Median ms | Worst ms | Local interrupts | Load duration | CPU s/s | Work by both workers |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Stock | [Idle](idle/01-oneshot-baseline/timers.tap) | 0/12 | 0.762 | 2.246 | 718 | — | — | — |
| 1 | Custom | [Idle](idle/01-oneshot-custom/timers.tap) | 0/12 | 1.031 | 4.636 | 173 | — | — | — |
| 1 | Stock | [CPU](cpu/01-oneshot-baseline/timers.tap) | 0/12 | 0.188 | 1.950 | 122,217 | 61.12 s | 1.999 | 86,498.48 M iterations |
| 1 | Custom | [CPU](cpu/01-oneshot-custom/timers.tap) | 0/12 | 0.171 | 3.725 | 32,776 | 61.12 s | 2.000 | 87,970.09 M iterations |

Local interrupts are the change in the guest LOC counters across both vCPUs. The counters cover the whole test, including the time between waits. Load duration starts when both workers are ready. The idle control has no load workers. CPU s/s sums both workers' CPU time per elapsed second. A value near 2 means both vCPUs stayed busy. File operations and memory sweeps also consume CPU time.

[Interactive comparison](report.html) · [Individual waits, worker counters and matched differences](report.json)
