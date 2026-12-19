# Repeated timer tests

12 independent boots, with 3 repetitions per kernel and accelerator. Each boot ran the same two upstream binaries.

The latency metric is the maximum signal delivery lateness reported by `set-timer-lat` for relative periodic `CLOCK_MONOTONIC` timers, in milliseconds. Each boot contributes one maximum. Ranges describe the observed boots.

| Accelerator | Kernel | nsleep-lat failures | set-timer-lat failures | Median [min, max], ms |
|---|---|---:|---:|---:|
| kvm | baseline | 3/3 | 3/3 | 90.55 [85.83, 90.59] (n=3) |
| kvm | custom | 3/3 | 3/3 | 85.39 [52.78, 88.70] (n=3) |
| tcg | baseline | 0/3 | 0/3 | 0.88 [0.59, 1.13] (n=3) |
| tcg | custom | 0/3 | 0/3 | 0.72 [0.35, 1.42] (n=3) |

### Per-boot evidence

| Accelerator | Rep | Kernel | Clocksource | nsleep-lat | set-timer-lat | Timer max, ms | vCPU wait, nsleep-lat | vCPU wait, set-timer-lat | Guest steal, both programs |
|---|---:|---|---|---|---|---:|---:|---:|---:|
| kvm | 1 | baseline | `kvm-clock` | FAIL | FAIL | 90.55 | <0.001% | <0.001% | 0.00% (0 ticks) |
| kvm | 1 | custom | `kvm-clock` | FAIL | FAIL | 88.70 | <0.001% | <0.001% | 0.00% (0 ticks) |
| kvm | 2 | baseline | `kvm-clock` | FAIL | FAIL | 90.59 | <0.001% | <0.001% | 0.00% (0 ticks) |
| kvm | 2 | custom | `kvm-clock` | FAIL | FAIL | 52.78 | <0.001% | <0.001% | 0.00% (0 ticks) |
| kvm | 3 | baseline | `kvm-clock` | FAIL | FAIL | 85.83 | <0.001% | <0.001% | 0.00% (0 ticks) |
| kvm | 3 | custom | `kvm-clock` | FAIL | FAIL | 85.39 | <0.001% | <0.001% | 0.00% (0 ticks) |
| tcg | 1 | baseline | `hpet` | PASS | PASS | 0.88 | <0.001% | <0.001% | 0.00% (0 ticks) |
| tcg | 1 | custom | `tsc` | PASS | PASS | 0.35 | <0.001% | <0.001% | 0.00% (0 ticks) |
| tcg | 2 | baseline | `hpet` | PASS | PASS | 1.13 | <0.001% | <0.001% | 0.00% (0 ticks) |
| tcg | 2 | custom | `tsc` | PASS | PASS | 0.72 | <0.001% | <0.001% | 0.00% (0 ticks) |
| tcg | 3 | baseline | `tsc` | PASS | PASS | 0.59 | <0.001% | <0.001% | 0.00% (0 ticks) |
| tcg | 3 | custom | `tsc` | PASS | PASS | 1.42 | <0.001% | 0.002% | 0.00% (0 ticks) |

Host wait is Linux scheduler run-queue wait divided by observed vCPU-thread wall time, summed across interval pairs wholly inside a test phase. It covers runnable QEMU vCPUs waiting in WSL. Windows and Hyper-V scheduling remain outside this counter. A phase average cannot identify the cause of an individual wakeup. Unverified means no wait increment was seen and scheduler accounting was off or unknown. The last column shows the guest's `/proc/stat` steal ticks as a fraction of total CPU ticks across both tests; zero can also mean steal accounting was unavailable.

### Within-repetition differences

| Comparison | Median [min, max] difference, ms | Complete pairs |
|---|---:|---:|
| kvm custom minus kvm baseline | -1.85 [-37.81, -0.44] | 3 |
| tcg custom minus tcg baseline | -0.42 [-0.53, 0.83] | 3 |
| tcg baseline minus kvm baseline | -89.46 [-89.67, -85.24] | 3 |
| tcg custom minus kvm custom | -83.97 [-88.35, -52.06] | 3 |

### Direct WSL reference

One run outside QEMU used WSL kernel `6.6.87.2-microsoft-standard-WSL2` and clocksource `tsc`. The two test executables matched the guest binaries by SHA-256. The reference recorded **FAIL** for `nsleep-lat`, **FAIL** for `set-timer-lat`, and **3.14 ms** for the same relative periodic monotonic timer maximum.

This ordinary-user run has different permissions, CPU availability, and a different kernel from the root-run Ubuntu guests. Alarm-clock support may differ. This single reference gives context for the parent environment and is excluded from the matched comparisons.


### KVM clocksource controls

Each row is a separate boot that requested one guest clocksource with the same KVM settings, kernel image, initramfs and test binaries as its default KVM runs. The guest recorded the selected clocksource immediately before the tests. The metric is the same monotonic relative periodic timer maximum.

| Kernel | Default KVM clocksources | Requested | Observed | Request selected? | nsleep-lat | set-timer-lat | Timer max, ms |
|---|---|---|---|---|---|---|---:|
| baseline | kvm-clock | tsc | kvm-clock | no | FAIL | FAIL | 84.40 |
| custom | kvm-clock | tsc | kvm-clock | no | FAIL | FAIL | 88.95 |
| baseline | kvm-clock | hpet | hpet | yes | PASS | PASS | 0.84 |
| custom | kvm-clock | hpet | hpet | yes | PASS | PASS | 0.83 |

A fallback leaves the requested intervention unconfirmed. These single-boot observations are separate from the repeated matrix.


### Configuration and scope

- baseline used `6.8.0-155-generic` (kernel SHA-256 `83c9ad01c3198d234cdf451e416bb10f969c369b04855be1b5bcf9133b0c13cd`).
- custom used `6.8.12-timerlab` (kernel SHA-256 `07085e601c8e8022a238f29a42b71b86ceeab4d099edbd0d6c0b4c552deb64f5`).
- kvm used `-machine pc-i440fx-10.0 -accel kvm -cpu Nehalem-v1 -smp 2 -m 1024M -nic none -display none -monitor none -serial stdio -no-reboot -append console=ttyS0\,115200\ rdinit=/init\ panic=-1\ loglevel=4\ lab.focus=1`.
- Observed kvm guest clocksources were kvm-clock.
- tcg used `-machine pc-i440fx-10.0 -accel tcg\,thread=multi -cpu Nehalem-v1 -smp 2 -m 1024M -nic none -display none -monitor none -serial stdio -no-reboot -append console=ttyS0\,115200\ rdinit=/init\ panic=-1\ loglevel=4\ lab.focus=1`.
- Observed tcg guest clocksources were hpet, tsc.

The same-accelerator kernel contrast changes several kernel build settings together. WSL and the physical host are shared across all trials. Accelerator changes can also affect the guest clocksource and CPU features. These comparisons measure sensitivity to the tested combinations.

For per-clock diagnostics use `--clocks-tsv`. The nanosleep test prints a ten-sleep average excess only when it breaches the 40 ms bound. Blank values on passed or skipped clock checks have no exact reported measurement. The signal timer rows record explicit maxima for each measured clock and mode; remaining checks for early delivery and counts are preserved in each boot's `timers.tap`.
