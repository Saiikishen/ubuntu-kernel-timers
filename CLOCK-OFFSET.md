# Why WSL ran ahead of the Hyper-V clock

Two services steered the same WSL kernel clock toward different references. Ubuntu's `systemd-timesyncd` stepped wall time forward after receiving replies from `ntp.ubuntu.com`. WSL's system-distribution `chronyd` selected the Hyper-V precision clock (`PHC0`) and slowed the clock between steps. Five minutes of direct reads showed nine jumps, roughly 35 seconds apart. Each left WSL 2.65–2.69 seconds ahead of Hyper-V. The lead then shrank by 83.33 milliseconds per second while the 9,167 µs tick was active. [Direct measurements](results/clock-offset/direct/summary.json) · [NTP replies and kernel writes](results/clock-offset/joined-steps.tsv)

![Five minutes of WSL wall time minus the Hyper-V clock. Nine abrupt forward steps interrupt a declining offset. The lower panel shows the WSL kernel tick.](results/clock-offset/direct/offset.png)

## Following one jump

| Observation | Measurement |
|---|---:|
| WSL wall time minus Hyper-V just before the jump | +0.205096 s |
| Ubuntu's estimated correction from NTP packet 4 | +2.484568 s |
| Successful kernel offset injection by `systemd-timesyncd` at 153.677931 raw seconds since boot | +2.484568357 s |
| Change in WSL realtime minus WSL monotonic across the step | +2.484568357 s |
| WSL wall time minus Hyper-V at the next sample | +2.681324 s |

The before and after reads are about 100 ms apart. WSL lost about 8.3 ms against Hyper-V during that interval even as the wall-clock adjustment took effect. Across all seven jumps inside both the direct sampler and kernel trace windows, the measured wall steps agreed with the kernel injections to within 8 ns in the recorded values. The typical clock-read bracket was 1.4 µs. [First NTP reply captured](results/clock-offset/ntp/first-status.txt) · [Direct step intervals](results/clock-offset/direct/events.tsv) · [Kernel events](results/clock-offset/step-events/events.txt)

The kernel trace started after the first two directly observed jumps and continued past the direct sampler. It recorded eight successful injections, all by the same task. A counter restricted to the Ubuntu service's own PID independently recorded three of them. We recovered NTP replies for seven of the eight injections. Their computed offsets agreed with the kernel requests to within 0.6 µs. Ubuntu reported a 32-second poll interval on its adjusted clock. Upstream systemd 255 uses a 0.4-second threshold for switching from gradual adjustment to a clock step. [PID attribution](results/clock-offset/step-events/ubuntu-writer.txt) · [NTP timestamps](results/clock-offset/ntp/packets.tsv) · [systemd adjustment code](https://github.com/systemd/systemd/blob/v255/src/timesync/timesyncd-manager.c#L205-L251)

## Which clock moved?

The direct sampler read the Hyper-V device 9,000 times, using the narrowest of three brackets at each of 3,000 sample times. At the nine jumps, Hyper-V elapsed time and WSL raw elapsed time agreed within the measurement brackets. The instrumented kernel received 60 Hyper-V time-sample callbacks. Their host-minus-reference calibration varied by 29.1 µs peak to peak. The trace saw zero Hyper-V wall-set work items and zero suspend or resume events. [Read brackets and clock identity](results/clock-offset/direct/metadata.json) · [Probe counts](results/clock-offset/step-events/probe-profile.tsv) · [Hyper-V driver in this WSL kernel](https://github.com/microsoft/WSL2-Linux-Kernel/blob/linux-msft-wsl-6.6.87.2/drivers/hv/hv_util.c#L271-L392)

Windows provided an outside check. In all 2,553 overlapping exchanges, the Hyper-V time interpolated at the WSL read fell between the Windows UTC timestamps taken before sending the request and after receiving the reply. The median Windows round trip was 0.673 ms. Across that window, the Windows UTC-minus-QPC midpoint varied by 0.227 ms peak to peak. Windows and Hyper-V therefore agreed at the resolution needed to resolve these multi-second jumps. Windows Time reported `Stopped` when queried. We did not measure when the two time references first diverged or establish their absolute accuracy against an external standard. [Per-exchange bounds](results/clock-offset/windows/phc-comparison.tsv) · [Windows service status](results/clock-offset/windows/time-service.txt) · [Windows UTC and QPC](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps)

## What can we recover about the original 1.35 seconds?

A subsequent Windows-native NTP capture measured the host's offset against three providers and checked earlier Windows Time, hibernation and WSL startup records. [When Windows fell behind network time](WINDOWS-NTP.md)

The original boot's journal recorded a **+2.884138 s** change in wall time relative to monotonic ending at **14:09:01.158 UTC**. The next clock-change notification came at **14:09:36.010 UTC**, with a **+2.457459 s** net change since the first notification. The **14:09:27 UTC** chrony snapshot falls between them. In the earlier kernel trace, the `systemd-timesyn` task triggered a timing recalculation approximately 0.27 ms and 0.23 ms before those respective notifications. All 21 such recalculations aligned within 0.5 ms of a journal clock-change notice when mapped from raw to monotonic time. That trace recorded tick recalculation only. The successful offset-injection probes and NTP timestamps come from the later boot. [Original-boot timebase join](results/clock-offset/historical-join.tsv) · [Journal clock changes](results/clock-offset/chrony/historical-changes.tsv)

**1.352807403 s** was chrony's estimate of how far the system clock led its modeled reference. The original boot lacks a simultaneous Hyper-V device read at that instant. On the later boot, we saw chrony's estimate move from nearly zero to +1.518 s across a reference update while the directly measured lead stayed around +2.53 s. The historical evidence supports the same recurring clock conflict. The exact historical WSL-minus-Hyper-V difference at 14:09:27 remains unknown. [Original tracking report](results/tick-nsleep/discipline/chrony-status.txt) · [Aligned chrony and device readings](results/clock-offset/chrony/README.md) · [chrony 4.1 field definitions](https://chrony-project.org/doc/4.1/chronyc.html#tracking)

## Reproduce

From the repository root, start the following commands in separate PowerShell terminals so their windows overlap. Use a fresh output directory. Replace `Ubuntu` after both `-d` and `--distro` with the distribution name shown by `wsl.exe --list --quiet`. Start the PID counter once the probe recorder is running.

The original capture used Ubuntu on WSL with the Hyper-V PTP device and the existing time-service settings. The recorder enables the two private Hyper-V probes only on `6.6.87.2-microsoft-standard-WSL2`, where the driver layout was verified. On other x86-64 releases it attempts the standard timekeeping probes and records `hv_private_probes=False` in `step-events/host.txt`. A missing Hyper-V event in that mode tells us nothing about whether the driver updated its clock.

```powershell
wsl -d Ubuntu -u root --exec python3 -B trace/offset-steps.py results-new/step-events --seconds 300
wsl -d Ubuntu -u root --exec python3 -B trace/offset-sample.py results-new/direct --seconds 300
wsl -d Ubuntu -u root --exec python3 -B trace/offset-ntp.py results-new/ntp --seconds 300
python -B trace/windows-offset.py results-new/windows --seconds 300 --distro Ubuntu
wsl -d Ubuntu -u root --exec python3 -B trace/offset-writer-pid.py results-new/step-events/ubuntu-writer.txt --seconds 80
```

The [chrony capture instructions](results/clock-offset/chrony/README.md) cover the system-distribution watcher and historical journal extraction. To regenerate the figure and joined results from the archived data, run the following with Python and Matplotlib.

```powershell
python -B trace/analyze-offset-samples.py results/clock-offset/direct --plot
python -B trace/analyze-chrony-watch.py results/clock-offset/chrony results/clock-offset/direct
python -B trace/join-clock-offset.py results/clock-offset --original results/tick-nsleep/discipline
```
