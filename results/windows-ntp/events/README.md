# Windows clock and time-service history

Windows retained System records beginning **7 October 2026 05:45 UTC** and Windows Time Operational records beginning **15 October 06:33 UTC**. The exports contain configured source names, time values, event IDs, and record numbers. Time-service start/stop and clock-set records answer different questions from simultaneous network time measurements. [Log coverage](coverage.tsv) · [Microsoft event descriptions and logging thresholds](https://learn.microsoft.com/en-us/windows-server/networking/windows-time-service/windows-time-for-traceability)

## 18–19 December

| UTC | Windows record |
|---|---|
| Dec 18 06:29:07 | Kernel-General 142719 recorded a **+2.2011259 s** application-requested set. The time service recorded the corresponding set (10476) and selected `0.pool.ntp.org` (10477). |
| Dec 19 04:37:29 | Windows set time from the hardware clock on return from overnight hibernation. Its +61,946.4235435 s change spans that sleep. |
| 05:52:25 | Windows Time started. The recorded threshold for stepping the clock was 1 s. The client received valid time data from four pool server names. |
| 05:52:41 | Windows Time selected `2.pool.ntp.org`, local stratum 3. Its recorded set coincided with a **+0.0008763 s** kernel wall-clock change. The service stopped with success at 05:52:41.378 UTC. |
| 08:03:48 | Windows synchronized with the hardware clock, advancing displayed system time **797.9000253 s**. The wake record spans 07:50:24–08:03:50 UTC. These timestamps cover the hibernation interval. |
| 08:03:48–14:38 | No later kernel clock set or Windows Time restart appears in the retained channels as of collection. |

There is no December 19 event 260 phase estimate. Source selection and the size of the 05:52 set do not supply the network packet timestamps or a bound on the offset against `ntp.ubuntu.com`. The one-second threshold describes how Windows normally handles a sufficiently large accepted offset. Both wake events use timestamp readings from this machine, so neither measures the RTC's error against UTC. Windows also throttles frequency-adjustment audit events. [Time service](time-service.tsv) · [Step threshold at startup](start-threshold.tsv) · [Pool reachability](pool-reachability.tsv) · [Windows clock sets](kernel-clock-sets.tsv) · [Sleep and wake](wake.tsv) · [Microsoft clock-correction algorithm](https://learn.microsoft.com/en-us/windows-server/networking/windows-time-service/windows-time-service-tools-and-settings)

## How far back the pattern goes

The System channel contains **41** forward application-requested `svchost.exe` clock sets larger than one second and zero backward sets of that size from that executable. The earliest is **+1.9132191 s at 04:54:49 UTC on October 9**. Another System record shows Windows selecting `0.pool.ntp.org` 1.1 ms later. On October 20 Windows advanced by +2.3327874 s, on December 7 by +3.7099629 s, and on December 13 by +2.8257155 s. These are separate corrections. They establish earlier episodes where Windows moved its clock forward near a network synchronization. They do not date the onset of the gap measured on December 19. [Kernel clock sets](kernel-clock-sets.tsv) · [Selected sources](pool-reachability.tsv)

Windows' event 260 snapshots also report +2.2341983 s against `0.pool.ntp.org` on November 3 and +2.3572409 s on December 5. Those rows have approximately 10 s of reported root dispersion and nonzero last-sync error fields. Preserve those quality fields when interpreting the estimates. Rows with a zero phase offset, a 1601 last-successful-sync timestamp and the local CMOS source carry no network comparison. [Status snapshots](time-service.tsv)

From PowerShell in the repository, read the retained logs into a new directory with `./trace/windows-time-events.ps1 -OutputDirectory results-new/events`. The capture leaves the Windows time service and log settings untouched.
