# Full timer suite from a fresh TimerLab checkout

On 19 December 2026, Ubuntu `6.8.0-155-generic` and the local `6.8.12-timerlab` build each **passed seven of nine programs**. The same two latency tests failed. One-shot timers showed the largest difference within a program. One of 12 cases crossed the limit in the stock guest and all 12 did in the custom guest.

[Generated comparison and input hashes](comparison.md) · [Stock TAP](baseline/timers.tap) · [Custom TAP](custom/timers.tap)

## All nine programs

| Program | Stock | Custom | What the guest recorded |
| --- | --- | --- | --- |
| `posix_timers` | PASS | PASS | All six checks passed. |
| `nanosleep` | PASS | PASS | Six supported cases passed and six clock IDs were skipped. |
| `nsleep-lat` | FAIL | FAIL | Four of six supported clocks failed on stock and six of six on custom. Both skipped three unsupported clock IDs. |
| `set-timer-lat` | FAIL | FAIL | 13 of 24 maximum latency checks failed on stock and 24 of 24 on custom. |
| `mqueue-lat` | PASS | PASS | The message queue latency check passed. |
| `inconsistency-check` | PASS | PASS | Eleven clock cases passed and one unknown clock ID was skipped. |
| `raw_skew` | PASS | PASS | The clock drift check passed. |
| `threadtest` | PASS | PASS | Eight threads completed the 30-second consistency check. |
| `rtcpie` | PASS | PASS | Each guest counted 20 interrupts at each of six rates from 2 to 64 Hz. |

Each guest reported a single TAP plan of nine programs and completed all nine in order. No program timed out or was skipped. The ten skips per guest were individual clock cases within programs. Both runners returned zero. The table uses each program's top-level TAP result.

## How the latency tests failed

`nsleep-lat` checks the **mean excess across ten sleeps**. It fails a group above 40 ms. The table gives the first failing mean reported for each supported clock. A relative failure can stop the test for that clock before it tries the absolute mode.

| Clock | Stock | Custom |
| --- | ---: | ---: |
| `CLOCK_REALTIME` | PASS | 88.713 ms relative |
| `CLOCK_MONOTONIC` | PASS | 88.047 ms relative |
| `CLOCK_BOOTTIME` | 50.307 ms absolute | 91.033 ms relative |
| `CLOCK_REALTIME_ALARM` | 51.486 ms relative | 91.141 ms relative |
| `CLOCK_BOOTTIME_ALARM` | 42.379 ms relative | 90.938 ms relative |
| `CLOCK_TAI` | 57.296 ms absolute | 91.206 ms relative |

`set-timer-lat` checks the **maximum delay**. A case passes below 40 ms. Its nested totals line shows zeros even on failure, so the individual measurements and the program exit status matter.

| Measurement | Stock | Custom |
| --- | ---: | ---: |
| Periodic cases at or above 40 ms | 12/12 | 12/12 |
| Largest periodic delay | 90.741 ms | 89.436 ms |
| One-shot cases at or above 40 ms | 1/12 | 12/12 |
| Largest one-shot delay | 40.471 ms | 88.619 ms |
| Checks reporting an early timer | 0/24 | 0/24 |
| One-shot timers firing exactly once | 12/12 | 12/12 |

The original [stock](../baseline/timers.tap) and [custom](../custom/timers.tap) boots had zero and nine one-shot latency failures respectively. The direction repeated, but the counts changed. The kernels differ in several settings, including 1,000 Hz versus 250 Hz, and ran consecutively under nested virtualization. These observations cannot isolate a kernel configuration effect from changing host timing.

## Reproduction and verification

The capture used a clean clone of [commit 14aad5c](https://github.com/Saiikishen/ubuntu-kernel-timers/commit/14aad5c3b7be2855b904092e8aa768f73f961245) and the existing [prepared WSL lab](../../USAGE.md#run-a-live-measurement). From PowerShell the command was

```powershell
python -B timerlab.py run --compare --output runs/pair
```

The two complete suites used different kernel images and distinct guest boot IDs. Both selected `kvm-clock` under KVM. The host manifests recorded identical QEMU and initramfs hashes and launch settings. The guest kernel command lines, installed selftest hashes, source version and program lists matched.

The command then performed a **third, separately instrumented stock boot**. Its [trace report](report.md) describes only that boot. TimerLab matched 70 of 70 final host timers and reconstructed all seven one-second group verdicts. WSL RAW and Windows both exceeded the 40 ms bound for all five failing groups. The observers started after the paired suites ended, so their samples cannot establish the cause of either suite's delays.

To check this capture from the results commit without a VM, run these commands from the repository root.

```sh
python -B -m unittest discover -s tests -p test_full_comparison.py -v
python timerlab.py analyze results/v1-comparison
```

The checks decode both serial archives, compare each of the 13 files per guest against the extracted copy, check the console TAP against the saved program output, validate individual outcomes and rebuild the paired report. The second command reprocesses the trace and generates the comparison in a new directory under `runs/`.

The published custom guest's `kernel-version.txt` and its embedded copy in `serial.log` replace the local builder account and hostname with `builder@redacted-vm`. The test output, configuration and kernel image hash are unchanged. The original custom serial log had SHA-256 `f03db41abff083188241d59822f46082a02c7adc09800e4d24c14625d8e47a43`.
