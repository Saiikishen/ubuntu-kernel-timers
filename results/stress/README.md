# One-shot timer delays under guest load

[Open the full report](report.md) · [Interactive chart](report.html) · [JSON measurements](report.json) · [Capture plan](stress-plan.json)

Ubuntu `6.8.0-155-generic` and the custom `6.8.12-timerlab` kernel ran together in 16 batches on one WSL2 boot. Each batch measured 12 one-second waits per kernel. Four rounds rotated the profiles so that each occupied every position once. Both guests used the same probe, stress worker, filesystem image, QEMU build, default tick policy and VM settings apart from the profile selector.

**No wait missed the 40 ms limit.** All six loaded kernel and workload combinations had a lower guest median and a higher 95th percentile than their idle controls. P95 is the third-largest delay in a sample of 48.

| Load | Stock P95 | Custom P95 | Stock worst | Custom worst |
| --- | ---: | ---: | ---: | ---: |
| [Idle](idle/) | 0.839 ms | 0.806 ms | 1.109 ms | 2.973 ms |
| [CPU](cpu/) | 2.426 ms | 3.596 ms | 4.876 ms | 3.774 ms |
| [Memory](memory/) | 2.273 ms | 5.321 ms | 3.223 ms | 5.454 ms |
| [File I/O](io/) | 2.046 ms | 3.749 ms | 2.316 ms | 4.346 ms |

## What the data supports

The largest delay was a relative `CLOCK_REALTIME` wait on the custom kernel during memory sweeps. That guest's memory P95 was about 6.6 times its idle P95. The three workloads kept both vCPUs busy, using 1.997 to 2.000 worker CPU seconds per elapsed second. File I/O used guest tmpfs. The custom kernel has block-device drivers disabled. These results cannot describe storage hardware latency.

Guest local timer activity rose sharply with the load. The stock guest recorded a median of 696 local timer interrupts at idle and over 122,000 under each workload. The custom guest recorded about 173 at idle and over 30,000 under load. This is consistent with less time in tickless idle. The experiment did not trace individual scheduler decisions, so it cannot establish the cause of a given delay.

The original probe placed both markers outside the guest clock reads. Host RAW upper bounds support all 384 passes. Of 288 load-versus-idle matches, 286 passed the clock rate checks. None has the inner markers needed to bound the host change, so the current analysis excludes all 288 from the filtered comparison. For example, the stock guest reported a memory median of 0.284 ms and the upper bound on the host median was 2.068 ms. The guest differences remain descriptive. These recordings cannot establish that the host observed an improvement.

## Reproduce offline

From the checkout, run

```sh
python timerlab.py analyze results/stress
python -B -m unittest discover -s tests -p "test_stress*.py" -v
```

The [stress guide](../../STRESS.md) describes the guest workloads and live commands. Open `report.html` locally to view the chart. Each guest directory contains the timer output, guest serial archive, worker identity, host clocks and RAW marker timestamps. The loaded boots also include progress counters. Machine-local launcher paths and empty sampler logs are omitted.
