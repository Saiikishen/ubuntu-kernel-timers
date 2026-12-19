# When did Windows fall behind network time?

Windows itself read about **2.68 seconds behind public network time** on December 19, 2026. A Windows process queried Ubuntu, Cloudflare and Google directly. The exact pool server Windows had selected that morning also reported a similar offset that afternoon. Hyper-V's clock in WSL derives its wall time from a Windows host sample plus elapsed reference-counter time. In the preceding trace, all 2,553 Windows exchanges bracketed the corresponding Hyper-V readings. This explains why both clocks showed the same lag. [Native Windows measurements](results/windows-ntp/network/README.md) · [Windows versus Hyper-V](CLOCK-OFFSET.md) · [Hyper-V driver's clock calculation](https://github.com/microsoft/WSL2-Linux-Kernel/blob/linux-msft-wsl-6.6.87.2/drivers/hv/hv_util.c#L271-L321)

![Clock offsets on December 19. The upper plot shows WSL startup estimates and archived Windows comparison intervals. The lower plot shows Windows directly querying the three network services.](results/windows-ntp/offset-history.png)

## December 19 timeline

Positive offsets mean the network source was ahead. Times are UTC. A WSL startup estimate compares the accepted NTP time with Linux wall time immediately before Ubuntu's first recorded correction in that boot.

| UTC | What the records show |
|---|---|
| 04:40 | WSL's startup estimate was **+0.758 s** after a 04:37 Windows resume. |
| 05:52:25–05:52:41 | Windows' scheduled time task ran, W32Time received valid replies, selected `2.pool.ntp.org`, advanced wall time by **0.8763 ms**, then stopped successfully. The logs lack a contemporaneous network phase estimate. The size of the adjustment alone cannot establish Windows' UTC accuracy. |
| 07:50–08:03 | Windows hibernated. On resume it advanced its wall clock **797.900 s** from the hardware clock. Most of this represents time spent asleep. There was no simultaneous network reading to measure any residual error introduced on resume. |
| 09:16, 10:54, 13:18 | WSL startup estimates reached **+1.948, +2.118 and +2.533 s**. |
| 14:05, 14:24 | WSL startup estimates reached **+2.613 and +2.696 s**. |
| **14:27:30.978** | **Earliest independently bounded Windows comparison recovered for this episode.** An archived Ubuntu NTP reply lay inside a Windows-timestamped interval, placing the server **2.506–2.912 s ahead of Windows** even allowing unequal transit times. The table time for this packet comes from the server. |
| 14:36–14:39 | A new WSL boot gave a startup estimate of **+2.654 s**. The first native Windows series returned median offsets of **+2.716 s** for Ubuntu, **+2.681 s** for Cloudflare and **+2.678 s** for Google. The exact IPv6 peer selected by Windows that morning returned **+2.680 s** in a separate series. |

Between 09:16 and 14:24 the startup estimates increased by **0.748 s over 5 h 8 min**, about **40 parts per million** between those two observations. Each boot has its own Linux clock initialization and NTP exchange. This trend supports accumulation during the day. It cannot locate the first change in Windows time, resolve steps between observations, or assign a rate to the hardware clock. [Original WSL timestamp pairs and assumptions](results/windows-ntp/history-wsl/README.md) · [Windows event timeline](results/windows-ntp/events/README.md) · [Archived Windows bounds](results/windows-ntp/history-wsl/archived-brackets.tsv)

## Did the offset grow while we watched Windows?

Three Windows-native series recorded **90 valid replies** from Ubuntu, Cloudflare and Google over approximately 13 minutes. In the first Cloudflare exchange at 14:36:39, the outbound timestamp bounded the server's lead above by **2.680724 s**. In the final exchange at 14:49:33, the return timestamp bounded it below by **2.690458 s**. Even with unequal network travel times, those two replies from the same IP differed in their offset against Windows by **at least 9.73 ms**. The Windows send-side UTC-minus-performance-counter values spanned only **62.4 µs** across all 90 requests. [First series](results/windows-ntp/network/packets.tsv) · [Second series](results/windows-ntp/network/later/packets.tsv) · [Final series](results/windows-ntp/network/extended/packets.tsv)

The two bounding Cloudflare replies advertised **different reference IDs**. When we compared responses sharing both the same IP and the same reference ID, each pair of series still allowed a constant offset within its network delay. Allowing each server's advertised upstream delay and dispersion also widened the possible rate range. The direct probes establish a persistent multi-second host gap. The evidence for a gradual increase over hours comes from the WSL startup estimates. The direct measurement cannot assign the small short-term change uniquely to Windows' oscillator. [Change bounds by IP and reference ID](results/windows-ntp/growth-bounds.tsv) · [Linear rate bounds with and without upstream uncertainty](results/windows-ntp/rate-bounds.tsv)

## Why the discrepancy could persist

This PC was outside an Active Directory domain. Its Windows Time service used manual, triggered startup and its scheduled synchronization task had a one-day maintenance period. The service was stopped when inspected. Windows also reported that programmed time-of-day adjustments were disabled at the time of that query. No later W32Time synchronization or kernel wall-clock set appeared between the 08:03 resume and the final check at 14:49. These records explain how a discrepancy could persist for hours after a brief network sync. The morning's selected source, a successful task exit and a quiet event log do not date the first 2.7-second error. [Local settings and measured state](results/windows-ntp/windows-context.json) · [Final event IDs](results/windows-ntp/events/final-status.txt) · [Microsoft's time-adjustment API](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getsystemtimeadjustmentprecise) · [Windows Time service behavior on workgroup PCs](https://learn.microsoft.com/en-us/troubleshoot/windows-client/active-directory/w32time-not-start-on-workgroup)

The System log goes back to October 7. The first retained forward correction above one second near a pool synchronization was **+1.913 s on October 9**. Windows also stepped forward **+2.826 s on December 13** and **+2.201 s on December 18**. We compared 67 intervals between successive pool selections. All 41 intervals that ended with a net forward correction above one second contained a Windows startup or a hardware-clock reset. But 65 of all 67 intervals contained one of those events, and the two remaining intervals were under an hour long. That history establishes recurrence and leaves awake drift and resume error confounded. [Per-interval clock sets and boot counts](results/windows-ntp/sync-cycles.tsv) · [Original clock events and retention](results/windows-ntp/events/README.md)

No settings were changed and the machine was not put to sleep. The strongest historical limit is the lack of a network timestamp paired with Windows time on each side of the morning resume. The retained virtual-switch events also contained no packet identifier linking them to the earlier WSL NTP replies.

## Reproduce

From PowerShell 7 at the repository root, use a new output path for each collection. The [NTP guide](results/windows-ntp/network/README.md) covers native Windows probes. For the optional previous-peer check, pass the IP address of the peer selected on your machine. The [event guide](results/windows-ntp/events/README.md) and [WSL history guide](results/windows-ntp/history-wsl/README.md) describe the historical inputs. In the history command, replace `Ubuntu` after `-d` with the distribution name shown by `wsl.exe --list --quiet` for your experiment. Log retention and DNS answers can change.

```powershell
./trace/windows-time-context.ps1 -OutputFile results-new/windows-context.json
python -B trace/windows-ntp.py results-new/network
python -B trace/windows-ntp.py results-new/network/later --rounds 8 --interval 23
python -B trace/windows-ntp.py results-new/network/extended --rounds 5 --interval 75
```

To regenerate the rate bounds, synchronization intervals and figure from the archived inputs, run the following with Python and Matplotlib.

```powershell
python -B trace/windows-ntp-trend.py results/windows-ntp --plot-date 2026-12-19
```
