# TimerLab 1.1.0.dev0 | Linux/KVM

**PASS** across 2 guest boots. The host ran 6.6.87.2-microsoft-standard-WSL2 using tsc. Guest machine pc-i440fx-10.0, default idle ticks.

This is a WSL control. It cannot establish behaviour outside WSL.

**CPU pinning.** The QEMU launchers requested `--pin-cpus 1,6:12,14` in launch order. Each mask covers the entire VM and leaves the host free to schedule other tasks there.
Paired guests use the first mask for baseline and the second for custom on odd rounds, then swap masks on even rounds. A solo guest always uses the first mask.

## Observed delays

| Run | Probe failures | RAW corroborates failure | RAW agrees | Max excess | MONO ms per RAW s | Tick (us) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [01-nsleep-baseline](01-nsleep-baseline/timers.tap) | 0/60 | 0 | 30/60 | 1.341 ms | 1000.129 | 9900, 9974, 9986, 9992, 9995, 10000, 10001, 10002, 10003, 10004, 10010, 10011, 10014, 10022, 10023, 10067, 10075, 10146 |
| [01-nsleep-custom](01-nsleep-custom/timers.tap) | 0/60 | 0 | 30/60 | 3.442 ms | 1000.148 | 9900, 9974, 9986, 9992, 9995, 10000, 10001, 10002, 10003, 10004, 10010, 10011, 10014, 10022, 10023, 10067, 10075, 10146 |

01-nsleep-baseline had 0/12 failed probe groups at one second. The table includes every measured duration. Instrumentation could explain 0 of those threshold crossings.

01-nsleep-custom had 0/12 failed probe groups at one second. The table includes every measured duration. Instrumentation could explain 0 of those threshold crossings.

Each one-shot case fails at 40 ms or more. Each nsleep group averages ten sleeps and fails above 40 ms. Probe counts preserve the guest verdicts. Outer markers can establish a pass and inner markers can establish a failure. For nsleep, the relative loop has inner markers and absolute calls have outer markers. The rate is the median for one-second measurements.

**Check marker overhead.** The host interval disagreed with or could not resolve 60 guest verdicts. A single bound can leave the guest verdict unresolved.

## Failures and marker discrepancies

| Run | Clock | Mode | Request (ns) | Guest (ms) | Probe | RAW bounds (ms) | Host check | MONO ms per RAW s |
| --- | --- | --- | ---: | ---: | --- | ---: | --- | ---: |
| 01-nsleep-baseline | CLOCK_REALTIME | relative | 10 | 0.100904 | PASS | ≥ 0.099660 | uncertain | 1012.353 |
| 01-nsleep-baseline | CLOCK_REALTIME | relative | 1000 | 0.092960 | PASS | ≥ 0.090558 | uncertain | 1012.342 |
| 01-nsleep-baseline | CLOCK_REALTIME | relative | 100000 | 0.082916 | PASS | ≥ 0.081505 | uncertain | 1012.346 |
| 01-nsleep-baseline | CLOCK_REALTIME | relative | 10000000 | 0.273178 | PASS | ≥ 0.263409 | uncertain | 1012.393 |
| 01-nsleep-baseline | CLOCK_REALTIME | relative | 1000000000 | 0.562380 | PASS | ≥ 0.550855 | uncertain | 1010.787 |
| 01-nsleep-baseline | CLOCK_MONOTONIC | relative | 10 | 0.093402 | PASS | ≥ 0.092140 | uncertain | 990.866 |
| 01-nsleep-baseline | CLOCK_MONOTONIC | relative | 1000 | 0.091307 | PASS | ≥ 0.090117 | uncertain | 990.829 |
| 01-nsleep-baseline | CLOCK_MONOTONIC | relative | 100000 | 0.091763 | PASS | ≥ 0.090529 | uncertain | 990.780 |
| 01-nsleep-baseline | CLOCK_MONOTONIC | relative | 10000000 | 0.336318 | PASS | ≥ 0.331480 | uncertain | 990.819 |
| 01-nsleep-baseline | CLOCK_MONOTONIC | relative | 1000000000 | 0.823869 | PASS | ≥ 0.818851 | uncertain | 997.841 |
| 01-nsleep-baseline | CLOCK_BOOTTIME | relative | 10 | 0.112723 | PASS | ≥ 0.111048 | uncertain | 1001.787 |
| 01-nsleep-baseline | CLOCK_BOOTTIME | relative | 1000 | 0.097103 | PASS | ≥ 0.095445 | uncertain | 1001.788 |
| 01-nsleep-baseline | CLOCK_BOOTTIME | relative | 100000 | 0.122203 | PASS | ≥ 0.120627 | uncertain | 1001.788 |
| 01-nsleep-baseline | CLOCK_BOOTTIME | relative | 10000000 | 0.445575 | PASS | ≥ 0.439324 | uncertain | 1001.778 |
| 01-nsleep-baseline | CLOCK_BOOTTIME | relative | 1000000000 | 0.741283 | PASS | ≥ 0.736566 | uncertain | 1003.399 |
| 01-nsleep-baseline | CLOCK_REALTIME_ALARM | relative | 10 | 0.061384 | PASS | ≥ 0.053992 | uncertain | 1000.202 |
| 01-nsleep-baseline | CLOCK_REALTIME_ALARM | relative | 1000 | 0.048353 | PASS | ≥ 0.046667 | uncertain | 1000.188 |
| 01-nsleep-baseline | CLOCK_REALTIME_ALARM | relative | 100000 | 0.069281 | PASS | ≥ 0.067483 | uncertain | 1000.197 |
| 01-nsleep-baseline | CLOCK_REALTIME_ALARM | relative | 10000000 | 0.240100 | PASS | ≥ 0.226828 | uncertain | 1000.252 |
| 01-nsleep-baseline | CLOCK_REALTIME_ALARM | relative | 1000000000 | 1.340680 | PASS | ≥ 1.335138 | uncertain | 1000.122 |
| 01-nsleep-baseline | CLOCK_BOOTTIME_ALARM | relative | 10 | 0.044442 | PASS | ≥ 0.042839 | uncertain | 1000.162 |
| 01-nsleep-baseline | CLOCK_BOOTTIME_ALARM | relative | 1000 | 0.048146 | PASS | ≥ 0.046605 | uncertain | 1000.167 |
| 01-nsleep-baseline | CLOCK_BOOTTIME_ALARM | relative | 100000 | 0.059784 | PASS | ≥ 0.058175 | uncertain | 1000.177 |
| 01-nsleep-baseline | CLOCK_BOOTTIME_ALARM | relative | 10000000 | 0.235384 | PASS | ≥ 0.227998 | uncertain | 1000.147 |
| 01-nsleep-baseline | CLOCK_BOOTTIME_ALARM | relative | 1000000000 | 0.643379 | PASS | ≥ 0.637904 | uncertain | 999.515 |
| 01-nsleep-baseline | CLOCK_TAI | relative | 10 | 0.141897 | PASS | ≥ 0.138945 | uncertain | 1000.638 |
| 01-nsleep-baseline | CLOCK_TAI | relative | 1000 | 0.097358 | PASS | ≥ 0.094253 | uncertain | 1000.638 |
| 01-nsleep-baseline | CLOCK_TAI | relative | 100000 | 0.103337 | PASS | ≥ 0.101522 | uncertain | 1000.570 |
| 01-nsleep-baseline | CLOCK_TAI | relative | 10000000 | 0.304753 | PASS | ≥ 0.298736 | uncertain | 1000.585 |
| 01-nsleep-baseline | CLOCK_TAI | relative | 1000000000 | 0.320610 | PASS | ≥ 0.315531 | uncertain | 1000.252 |
| 01-nsleep-custom | CLOCK_REALTIME | relative | 10 | 0.094285 | PASS | ≥ 0.093058 | uncertain | 1016.532 |
| 01-nsleep-custom | CLOCK_REALTIME | relative | 1000 | 0.084320 | PASS | ≥ 0.083082 | uncertain | 1016.539 |
| 01-nsleep-custom | CLOCK_REALTIME | relative | 100000 | 0.095125 | PASS | ≥ 0.093840 | uncertain | 1016.532 |
| 01-nsleep-custom | CLOCK_REALTIME | relative | 10000000 | 0.307487 | PASS | ≥ 0.302834 | uncertain | 1016.587 |
| 01-nsleep-custom | CLOCK_REALTIME | relative | 1000000000 | 0.435178 | PASS | ≥ 0.429181 | uncertain | 1009.912 |
| 01-nsleep-custom | CLOCK_MONOTONIC | relative | 10 | 0.173447 | PASS | ≥ 0.171837 | uncertain | 990.955 |
| 01-nsleep-custom | CLOCK_MONOTONIC | relative | 1000 | 0.095814 | PASS | ≥ 0.094591 | uncertain | 990.955 |
| 01-nsleep-custom | CLOCK_MONOTONIC | relative | 100000 | 0.093996 | PASS | ≥ 0.092661 | uncertain | 990.914 |
| 01-nsleep-custom | CLOCK_MONOTONIC | relative | 10000000 | 0.312414 | PASS | ≥ 0.307942 | uncertain | 990.933 |
| 01-nsleep-custom | CLOCK_MONOTONIC | relative | 1000000000 | 3.441829 | PASS | ≥ 3.436822 | uncertain | 997.004 |
| 01-nsleep-custom | CLOCK_BOOTTIME | relative | 10 | 0.118059 | PASS | ≥ 0.116501 | uncertain | 999.512 |
| 01-nsleep-custom | CLOCK_BOOTTIME | relative | 1000 | 0.104325 | PASS | ≥ 0.102146 | uncertain | 999.517 |
| 01-nsleep-custom | CLOCK_BOOTTIME | relative | 100000 | 0.101735 | PASS | ≥ 0.100169 | uncertain | 999.526 |
| 01-nsleep-custom | CLOCK_BOOTTIME | relative | 10000000 | 0.367605 | PASS | ≥ 0.363343 | uncertain | 999.557 |
| 01-nsleep-custom | CLOCK_BOOTTIME | relative | 1000000000 | 0.456803 | PASS | ≥ 0.451935 | uncertain | 1003.064 |
| 01-nsleep-custom | CLOCK_REALTIME_ALARM | relative | 10 | 0.047580 | PASS | ≥ 0.045920 | uncertain | 1000.216 |
| 01-nsleep-custom | CLOCK_REALTIME_ALARM | relative | 1000 | 0.047812 | PASS | ≥ 0.046172 | uncertain | 1000.232 |
| 01-nsleep-custom | CLOCK_REALTIME_ALARM | relative | 100000 | 0.064592 | PASS | ≥ 0.062921 | uncertain | 1000.239 |
| 01-nsleep-custom | CLOCK_REALTIME_ALARM | relative | 10000000 | 0.258136 | PASS | ≥ 0.253635 | uncertain | 1000.231 |
| 01-nsleep-custom | CLOCK_REALTIME_ALARM | relative | 1000000000 | 0.368169 | PASS | ≥ 0.361603 | uncertain | 1000.166 |
| 01-nsleep-custom | CLOCK_BOOTTIME_ALARM | relative | 10 | 0.051335 | PASS | ≥ 0.049768 | uncertain | 999.181 |
| 01-nsleep-custom | CLOCK_BOOTTIME_ALARM | relative | 1000 | 0.053245 | PASS | ≥ 0.051701 | uncertain | 999.170 |
| 01-nsleep-custom | CLOCK_BOOTTIME_ALARM | relative | 100000 | 0.054039 | PASS | ≥ 0.052430 | uncertain | 999.175 |
| 01-nsleep-custom | CLOCK_BOOTTIME_ALARM | relative | 10000000 | 0.294541 | PASS | ≥ 0.288836 | uncertain | 999.168 |
| 01-nsleep-custom | CLOCK_BOOTTIME_ALARM | relative | 1000000000 | 0.735968 | PASS | ≥ 0.730543 | uncertain | 999.627 |
| 01-nsleep-custom | CLOCK_TAI | relative | 10 | 0.106781 | PASS | ≥ 0.105058 | uncertain | 999.563 |
| 01-nsleep-custom | CLOCK_TAI | relative | 1000 | 0.093430 | PASS | ≥ 0.091772 | uncertain | 999.570 |
| 01-nsleep-custom | CLOCK_TAI | relative | 100000 | 0.097866 | PASS | ≥ 0.096164 | uncertain | 999.567 |
| 01-nsleep-custom | CLOCK_TAI | relative | 10000000 | 0.486631 | PASS | ≥ 0.478408 | uncertain | 999.578 |
| 01-nsleep-custom | CLOCK_TAI | relative | 1000000000 | 0.425854 | PASS | ≥ 0.421627 | uncertain | 1000.247 |

## Comparison with recorded WSL runs

| Run | WSL failures | WSL rate | Same failed cases | Different inputs |
| --- | ---: | ---: | ---: | --- |
| 01-nsleep-baseline | 6/55 | 916.667 | 0 | shim_sha256 |
| 01-nsleep-custom | No matching capture | — | — | — |

Shared failures match clock, mode and duration. The WSL one-shot reference uses pair 07 for default ticks or 03 for periodic ticks. The WSL sleep control ran the stock guest alone. A second guest changes the load. Even matching binaries do not guarantee matching CPU features or scheduling.

RAW is a second interval measurement on the Linux host. Marker overhead, nested clocks and scheduling can affect it. This mode does not trace KVM deadlines or collect Windows receipts. A similar delay alone cannot identify its cause.

[Per-case evidence and capture identities](report.json)
