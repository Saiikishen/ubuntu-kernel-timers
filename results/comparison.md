# Ubuntu kernel timers selftests

| Guest | Kernel | Clocksource | Runner exit |
|---|---|---|---:|
| Baseline | `6.8.0-155-generic` | `kvm-clock` | 0 |
| Custom | `6.8.12-timerlab` | `kvm-clock` | 0 |

Both runs used the same installed timers collection from `Ubuntu linux-source-6.8.0 6.8.0-155.155`.

Both guests ran on `QEMU emulator version 11.1.50`.

Both boots used the following QEMU settings.

```sh
-machine pc-i440fx-10.0 -accel kvm -cpu host -smp 2 -m 1024M -nic none -display none -monitor none -serial stdio -no-reboot -append console=ttyS0\,115200\ rdinit=/init\ panic=-1\ loglevel=4
```

| Input | SHA-256 |
|---|---|
| QEMU executable | `d053dde4a904e1a5ecc003a62af637e7b95f8e416bc86095da7123e38b2f0e13` |
| Ubuntu guest initramfs | `fcd2f27f5f1d81913b17607fa2222e6569af87ad1f5c5bff01bb837169d4d7b0` |
| Baseline kernel image | `83c9ad01c3198d234cdf451e416bb10f969c369b04855be1b5bcf9133b0c13cd` |
| Custom kernel image | `07085e601c8e8022a238f29a42b71b86ceeab4d099edbd0d6c0b4c552deb64f5` |

| Program outcome | Baseline | Custom |
|---|---:|---:|
| PASS | 7 | 7 |
| FAIL | 2 | 2 |
| SKIP | 0 | 0 |
| TIMEOUT | 0 | 0 |
| XFAIL | 0 | 0 |

0 of 9 test programs changed outcome.

| Test program | Baseline | Custom |
|---|---|---|
| `posix_timers` | PASS | PASS |
| `nanosleep` | PASS | PASS |
| `nsleep-lat` | FAIL | FAIL |
| `set-timer-lat` | FAIL | FAIL |
| `mqueue-lat` | PASS | PASS |
| `inconsistency-check` | PASS | PASS |
| `raw_skew` | PASS | PASS |
| `threadtest` | PASS | PASS |
| `rtcpie` | PASS | PASS |
