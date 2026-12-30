# TimerLab 1.1.0.dev0 | Timer delays under load

**PASS** · 0 of 384 one-second waits were at least 40 ms late across 32 guest boots.

Host `6.6.87.2-microsoft-standard-WSL2` (wsl, `tsc`). Guest tick setting `default`.

- Stock kernel `6.8.0-155-generic`
- Custom kernel `6.8.12-timerlab`

## Guest delay beyond one second

| Kernel | Load | Misses | Median ms | P95 ms | Worst ms | RAW median bounds ms | RAW agrees | Host rate |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Stock | Idle | 0/48 | 0.376 | 0.839 | 1.109 | Upper only 0.733 | 48/48 | 1000.004 |
| Stock | CPU | 0/48 | 0.168 | 2.426 | 4.876 | Upper only 0.855 | 48/48 | 999.994 |
| Stock | Memory | 0/48 | 0.284 | 2.273 | 3.223 | Upper only 2.068 | 48/48 | 999.996 |
| Stock | File I/O | 0/48 | 0.172 | 2.046 | 2.316 | Upper only 0.920 | 48/48 | 999.988 |
| Custom | Idle | 0/48 | 0.353 | 0.806 | 2.973 | Upper only 0.564 | 48/48 | 1000.009 |
| Custom | CPU | 0/48 | 0.134 | 3.596 | 3.774 | Upper only 0.403 | 48/48 | 999.990 |
| Custom | Memory | 0/48 | 0.190 | 5.321 | 5.454 | Upper only 1.013 | 48/48 | 1000.002 |
| Custom | File I/O | 0/48 | 0.110 | 3.749 | 4.346 | Upper only 0.437 | 48/48 | 1000.005 |

The table pools all rounds. P95 uses nearest rank. Host RAW bounds use outer markers for the upper bound and inner markers for the lower bound. Legacy recordings have only an upper bound, which can support a pass but cannot establish a miss. RAW agreement counts corroborated deadlines. Host rate is median MONOTONIC milliseconds per RAW second.

## Matched change from idle

Each difference is the loaded guest delay minus the idle guest delay for the same kernel, round, clock and mode. The table takes the median of those guest differences.

| Kernel | Load | Median change ms | New misses | Recovered | Eligible pairs | Eligible median change ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Stock | CPU | -0.133 | 0 | 0 | 0/48 | — |
| Stock | Memory | -0.038 | 0 | 0 | 0/48 | — |
| Stock | File I/O | -0.136 | 0 | 0 | 0/48 | — |
| Custom | CPU | -0.151 | 0 | 0 | 0/48 | — |
| Custom | Memory | -0.027 | 0 | 0 | 0/48 | — |
| Custom | File I/O | -0.177 | 0 | 0 | 0/48 | — |

Eligible pairs require two-sided RAW bounds for both waits, agreement on both deadline verdicts and host rates within 5 ms per RAW second of 1,000 and each other. Idle and loaded waits ran in different boots. Clock adjustments, scheduling and changes in guest idle time can affect the differences. A dash means no eligible pairs. Host change bounds in JSON are null without inner markers. Even with both bounds, a range spanning zero cannot establish the direction of change.

## Individual boots

| Round | Kernel | Load | Misses | Median ms | Worst ms | Local interrupts | Load duration | CPU s/s | Work by both workers |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Stock | [Idle](idle/01-oneshot-baseline/timers.tap) | 0/12 | 0.467 | 1.109 | 711 | — | — | — |
| 1 | Custom | [Idle](idle/01-oneshot-custom/timers.tap) | 0/12 | 0.567 | 1.151 | 173 | — | — | — |
| 1 | Stock | [CPU](cpu/01-oneshot-baseline/timers.tap) | 0/12 | 0.238 | 4.876 | 121,876 | 61.13 s | 1.999 | 75,557.50 M iterations |
| 1 | Custom | [CPU](cpu/01-oneshot-custom/timers.tap) | 0/12 | 0.136 | 3.522 | 30,560 | 61.13 s | 2.000 | 77,324.35 M iterations |
| 1 | Stock | [File I/O](io/01-oneshot-baseline/timers.tap) | 0/12 | 0.270 | 2.316 | 122,140 | 61.13 s | 1.999 | 364.02 GiB read + written |
| 1 | Custom | [File I/O](io/01-oneshot-custom/timers.tap) | 0/12 | 0.126 | 4.346 | 30,557 | 61.12 s | 2.000 | 838.61 GiB read + written |
| 1 | Stock | [Memory](memory/01-oneshot-baseline/timers.tap) | 0/12 | 0.239 | 2.395 | 123,270 | 61.13 s | 1.999 | 432.56 GiB swept |
| 1 | Custom | [Memory](memory/01-oneshot-custom/timers.tap) | 0/12 | 0.152 | 5.454 | 30,906 | 61.15 s | 1.999 | 454.41 GiB swept |
| 2 | Stock | [CPU](cpu/02-oneshot-baseline/timers.tap) | 0/12 | 0.126 | 2.698 | 122,280 | 61.12 s | 1.999 | 84,311.21 M iterations |
| 2 | Custom | [CPU](cpu/02-oneshot-custom/timers.tap) | 0/12 | 0.145 | 3.619 | 30,572 | 61.11 s | 2.000 | 85,815.79 M iterations |
| 2 | Stock | [Memory](memory/02-oneshot-baseline/timers.tap) | 0/12 | 0.224 | 2.273 | 123,364 | 61.14 s | 1.999 | 457.88 GiB swept |
| 2 | Custom | [Memory](memory/02-oneshot-custom/timers.tap) | 0/12 | 0.265 | 5.451 | 31,017 | 61.13 s | 1.999 | 474.28 GiB swept |
| 2 | Stock | [Idle](idle/02-oneshot-baseline/timers.tap) | 0/12 | 0.291 | 0.598 | 717 | — | — | — |
| 2 | Custom | [Idle](idle/02-oneshot-custom/timers.tap) | 0/12 | 0.387 | 2.973 | 172 | — | — | — |
| 2 | Stock | [File I/O](io/02-oneshot-baseline/timers.tap) | 0/12 | 0.173 | 1.656 | 122,283 | 61.12 s | 1.999 | 419.08 GiB read + written |
| 2 | Custom | [File I/O](io/02-oneshot-custom/timers.tap) | 0/12 | 0.107 | 3.771 | 30,576 | 61.11 s | 2.000 | 1,143.38 GiB read + written |
| 3 | Stock | [Memory](memory/03-oneshot-baseline/timers.tap) | 0/12 | 0.295 | 1.800 | 123,221 | 61.17 s | 1.999 | 484.22 GiB swept |
| 3 | Custom | [Memory](memory/03-oneshot-custom/timers.tap) | 0/12 | 0.174 | 3.704 | 30,871 | 61.13 s | 1.999 | 510.38 GiB swept |
| 3 | Stock | [File I/O](io/03-oneshot-baseline/timers.tap) | 0/12 | 0.126 | 1.463 | 122,293 | 61.13 s | 1.999 | 433.98 GiB read + written |
| 3 | Custom | [File I/O](io/03-oneshot-custom/timers.tap) | 0/12 | 0.102 | 3.749 | 30,574 | 61.12 s | 1.999 | 1,082.11 GiB read + written |
| 3 | Stock | [CPU](cpu/03-oneshot-baseline/timers.tap) | 0/12 | 0.126 | 1.702 | 122,289 | 61.12 s | 2.000 | 87,538.27 M iterations |
| 3 | Custom | [CPU](cpu/03-oneshot-custom/timers.tap) | 0/12 | 0.097 | 3.774 | 30,572 | 61.11 s | 1.999 | 88,791.84 M iterations |
| 3 | Stock | [Idle](idle/03-oneshot-baseline/timers.tap) | 0/12 | 0.263 | 0.470 | 680 | — | — | — |
| 3 | Custom | [Idle](idle/03-oneshot-custom/timers.tap) | 0/12 | 0.369 | 0.483 | 170 | — | — | — |
| 4 | Stock | [File I/O](io/04-oneshot-baseline/timers.tap) | 0/12 | 0.142 | 1.704 | 122,301 | 61.11 s | 1.999 | 447.62 GiB read + written |
| 4 | Custom | [File I/O](io/04-oneshot-custom/timers.tap) | 0/12 | 0.109 | 3.664 | 30,576 | 61.12 s | 2.000 | 1,229.95 GiB read + written |
| 4 | Stock | [Idle](idle/04-oneshot-baseline/timers.tap) | 0/12 | 0.422 | 0.800 | 681 | — | — | — |
| 4 | Custom | [Idle](idle/04-oneshot-custom/timers.tap) | 0/12 | 0.129 | 0.266 | 178 | — | — | — |
| 4 | Stock | [Memory](memory/04-oneshot-baseline/timers.tap) | 0/12 | 0.307 | 3.223 | 123,573 | 61.30 s | 1.997 | 459.94 GiB swept |
| 4 | Custom | [Memory](memory/04-oneshot-custom/timers.tap) | 0/12 | 0.213 | 5.321 | 30,911 | 61.15 s | 1.999 | 487.78 GiB swept |
| 4 | Stock | [CPU](cpu/04-oneshot-baseline/timers.tap) | 0/12 | 0.212 | 2.053 | 122,295 | 61.13 s | 1.999 | 86,049.16 M iterations |
| 4 | Custom | [CPU](cpu/04-oneshot-custom/timers.tap) | 0/12 | 0.140 | 2.053 | 30,575 | 61.12 s | 2.000 | 87,629.69 M iterations |

Local interrupts are the change in the guest LOC counters across both vCPUs. The counters cover the whole test, including the time between waits. Load duration starts when both workers are ready. The idle control has no load workers. CPU s/s sums both workers' CPU time per elapsed second. A value near 2 means both vCPUs stayed busy. File operations and memory sweeps also consume CPU time.

Each memory worker touches one word per cache line in a private 96 MiB region. The work counter measures the span swept across repeated passes.

File I/O uses 4 KiB writes and reads on guest tmpfs. This exercises kernel file operations in memory and cannot measure physical disk latency.

[Interactive comparison](report.html) · [Individual waits, worker counters and matched differences](report.json)
