# Earlier WSL and Windows evidence

At **14:27:30.977734 UTC on December 19**, a reply from `ntp.ubuntu.com` puts the server **2.506–2.912 seconds ahead of Windows**. This bound uses only event ordering. The Windows process timestamped a request before Ubuntu sent the NTP packet, and timestamped a response after Ubuntu applied the packet's clock correction. The server's receive and transmit timestamps lie inside that exchange. Subtracting the later Windows timestamp from the server transmit time gives the lower bound. Subtracting the earlier Windows timestamp from the server receive time gives the upper bound. The interval accommodates network asymmetry and extra Windows–WSL sampling delay. It assumes continuous Windows UTC over this subsecond exchange, supported by the Windows UTC/QPC trace. The table includes all seven archived packets with matching kernel and Windows data. [Seven time brackets](archived-brackets.tsv) · [Windows UTC cross-check](../../clock-offset/windows/phc-comparison.tsv) · [NTP and kernel join](../../clock-offset/joined-steps.tsv)

## Earlier Linux observations

Ubuntu retained records for 19 WSL boots. Eighteen supplied a first available `systemd-timesyncd` synchronization and a matching `ntp.ubuntu.com` contact. The December 16 boot had no retained initial NTP result. In systemd 255, the daemon reads local monotonic and realtime just before the correction and stores **local realtime plus the accepted NTP offset** in `REALTIME_USEC`, together with the original `MONOTONIC_USEC`. The recording process below projects the preceding journal receipt's realtime to that monotonic instant and subtracts it from the daemon's target. Both Linux clocks share the same frequency slew. A separate wall step between the preceding receipt and the daemon's read would affect this estimate. The table records that time interval so it can be checked. [Boot coverage](retained-boots.tsv) · [Timestamp pairs, ages and estimates](first-sync.tsv) · [systemd v255 implementation](https://github.com/systemd/systemd/blob/v255/src/timesync/timesyncd-manager.c#L517-L569)

| Date and time of first available sync (UTC) | Estimated NTP minus pre-correction WSL wall time |
|---|---:|
| December 13, 08:17 | +0.047 s |
| December 15, 03:53 | +1.360 s |
| December 19, 04:40 | +0.758 s |
| December 19, 09:16 | +1.948 s |
| December 19, 10:54 | +2.118 s |
| December 19, 13:18 | +2.533 s |
| December 19, 13:35 | +2.540 s |
| December 19, 14:05 | +2.613 s |
| December 19, 14:24 | +2.696 s |

The December 19 samples support a growing discrepancy as seen from WSL's clock at distro startup. They leave hours between observations. WSL can change its wall clock independently of Windows, so these earlier values alone cannot date a Windows change. The table also retains the virtual CMOS whole-second boot reading and projects its half-second midpoint forward to first synchronization using Linux monotonic elapsed time. The RTC and the Hyper-V precision clock are distinct devices. The RTC extrapolation includes whole-second quantization and any error in extrapolated elapsed time. The Windows/Hyper-V capture later in the day supplies the independent Windows evidence. At inspection, the WSL system distribution's `/var/log/chrony`, `/var/lib/chrony` and `/var/log/journal` directories were empty. [WSL kernel RTC initialization](https://github.com/microsoft/WSL2-Linux-Kernel/blob/linux-msft-wsl-6.6.87.2/drivers/rtc/class.c#L41-L83) · [Direct Hyper-V evidence](../../clock-offset/direct/summary.json)

## Reproduce

From the project directory, run in PowerShell. The first command reads Ubuntu's currently retained journals. Retention may change between runs. The second derives bounds from the archived capture. Both commands write only to the named output directory.

```powershell
wsl -d Ubuntu -u root --exec python3 -B trace/windows-ntp-history.py results-new/history-wsl
python -B trace/windows-ntp-history.py results-new/history-wsl --archive results/clock-offset
```
