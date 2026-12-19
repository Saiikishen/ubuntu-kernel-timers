# Chrony's estimate and the original boot

The original `chronyc tracking` report at about 14:09:27 UTC on December 19, 2026 said WSL was **1.352807403 seconds fast** of chrony's estimate of reference time. Chrony had last processed a PHC0 reference measurement at 14:09:18 UTC. Its estimated local offset at that update was +0.261633813 s, and its root dispersion at query time was 9.326445580 s. These are different fields. The snapshot has no simultaneous read of Linux realtime and the Hyper-V device. [Original report](../../tick-nsleep/discipline/chrony-status.txt) · [chronyc 4.1 field definitions](https://chrony-project.org/doc/4.1/chronyc.html#tracking)

## What survives from that boot

The Ubuntu journal retained 2,255 entry receipt timestamps from boot `e02d4b02-1ed4-4e58-bee3-c9090db3ec3c`. Each row contains the wall and monotonic time of receipt. Subtracting the change in monotonic time from the change in realtime isolates changes in their relative offset. A common frequency slew affects both clocks. The elapsed time between entries limits how closely this method can locate each change. [Timestamp pairs](historical-journal.tsv) · [systemd timestamp definitions](https://www.freedesktop.org/software/systemd/man/latest/systemd.journal-fields.html#Address%20Fields)

| Adjacent journal receipts (UTC) | Elapsed MONOTONIC | Change in REALTIME minus MONOTONIC |
| --- | ---: | ---: |
| 14:05:36.825825 to 14:05:39.443621 | 0.004797 s | +2.612999 s |
| 14:08:51.859947 to 14:09:01.158129 | 6.414044 s | +2.884138 s |
| 14:09:01.158129 to 14:09:36.010039 | 32.394451 s | +2.457459 s |

The historical tracking snapshot falls inside the last interval. The journal alone cannot place that interval's change on either side of the query. After MONOTONIC 63.1 s, all 24 adjacent intervals whose net change exceeded 50 ms had positive changes, ranging from +2.167319 s to +3.019081 s. Each ended at a clock-change notice from `systemd-resolved.service`. The service detected the changes. Its message does not name the process that set the time. [Net changes](historical-changes.tsv) · [Clock-change receipt timestamps](historical-resolved.tsv)

## Direct comparison on the later boot

On boot `c51ab89b-2aa0-411e-82a6-dc53fffc396d`, a read-only watcher queried `tracking`, `sources` and `sourcestats` in the WSL system distribution. It captured 282 of each report between MONOTONIC_RAW 124.601 and 434.360 s. PHC0 was selected throughout, and the tracking records contained 37 distinct reference timestamps. The separate Ubuntu sampler read the Hyper-V PHC directly and bracketed 228 tracking queries before its capture ended. A positive number in both offset columns below means the Linux system clock was ahead. The last column gives the direct samples immediately before and after each query. [Original reports](reports.tsv) · [Aligned reports and PHC reads](tracking-direct.tsv)

| Query start in RAW seconds | System minus chrony's estimate | System minus PHC, before / after |
| ---: | ---: | ---: |
| 124.601 | −0.000005 s | +2.535082 / +2.535082 s |
| 125.620 | +1.517850 s | +2.535078 / +2.530386 s |
| 188.775 | +0.564302 s | −0.235334 / −0.243673 s |
| 189.883 | +0.204454 s | +2.615907 / +2.599239 s |

In the first pair, the device offset stayed within about 5 ms of its earlier value while chrony processed a new reference update and revised its estimate by about 1.52 s. In the second pair, the device offset crossed from negative to positive by more than 2.8 s while chrony's reference timestamp stayed the same. Both effects matter when interpreting a single tracking report.

Chrony 4.1's machine-readable tracking field 5 stores the pending correction. The analysis reverses its sign to express system-minus-chrony. The source report contains the adjusted last sample, the measured last sample and its error margin. Chrony's PHC driver initially measures the device against the system clock, then the refclock processing applies chrony's own correction and filter before the result reaches source selection. `sources` cannot recover each individual device read. The WSL 2.6.3 startup source configures polling of the driver every quarter second and processing at eight-second intervals. In this capture PHC0 was selected. [chronyc output source](https://github.com/mlichvar/chrony/blob/4.1/client.c#L1736-L1773) · [chrony PHC driver](https://github.com/mlichvar/chrony/blob/4.1/refclock_phc.c#L130-L152) · [refclock processing](https://github.com/mlichvar/chrony/blob/4.1/refclock.c#L411-L449) · [WSL startup](https://github.com/microsoft/WSL/blob/2.6.3/src/linux/init/main.cpp#L3557-L3572)

## Reproduce

From the repository root in Windows PowerShell, compile a static read-only watcher, then run it in the system distribution. Run the independent PHC capture concurrently and save both streams to new directories. The system distribution does not include a compiler. The following commands use a temporary executable at a shared path.

```powershell
New-Item -ItemType Directory results-new/chrony
wsl.exe -d Ubuntu --exec cc -O2 -Wall -Wextra -Werror -static trace/chrony-watch.c -o ../.clock-offset-chrony-watch
wsl.exe --system -u root --exec sh -c '../.clock-offset-chrony-watch 310 > results-new/chrony/reports.tsv'
python -B trace/analyze-chrony-watch.py results-new/chrony results-new/direct
```

To extract journal receipt times from an available boot, run the following in Ubuntu. The summarizer lists intervals with more than 50 ms absolute net change. The source files contain only the two clock readings and the boot ID.

```bash
boot=e02d4b02-1ed4-4e58-bee3-c9090db3ec3c
folder=results-new/chrony
sudo python3 -B trace/journal-clock-pairs.py collect "$boot" "$folder/historical-journal.tsv"
sudo python3 -B trace/journal-clock-pairs.py collect "$boot" "$folder/historical-resolved.tsv" --resolved-clock-changes
python3 -B trace/journal-clock-pairs.py summarize "$folder/historical-journal.tsv" "$folder/historical-changes.tsv"
```
