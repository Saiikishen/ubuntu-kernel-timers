# Windows versus public NTP

On December 19, 2026, Windows UTC ran about 2.7 s behind three public time services. A Windows process exchanged NTPv4 packets directly over UDP with the providers. The primary capture ran from 14:36:38.512 through 14:37:59.454 on the Windows UTC clock. All 25 replies passed validation. Even the smallest single-reply lower bound placed its server more than 2.557 s ahead of Windows. [Raw exchanges](packets.tsv) · [Resolved addresses and collection settings](meta.json) · [Statistics](summary.json)

| Provider | Accepted replies | Median server minus Windows | Fastest exchange | Offset allowed by its transit time |
|---|---:|---:|---:|---:|
| Ubuntu, three IPv4 addresses | 15 | +2.7164 s | 202.7 ms | +2.5878 to +2.7905 s |
| Cloudflare | 5 | +2.6809 s | 34.0 ms | +2.6468 to +2.6807 s |
| Google | 5 | +2.6779 s | 72.8 ms | +2.6379 to +2.7107 s |

The last column allows any division of the observed round trip between outbound and return transit. Assuming a common, nearly constant offset over the 81 s capture, the transit intervals of all 25 replies intersect at **+2.6633 to +2.6807 s**. This interval describes transport uncertainty against the servers' reported times. Each server's advertised root delay and root dispersion are also preserved. [Cloudflare’s NTP service](https://developers.cloudflare.com/time-services/ntp/) · [Google Public NTP](https://developers.google.com/time/)

## The former Windows peer

The exact IPv6 address recorded as a previous Windows time peer, `2402:1f00:8300:821::123`, responded to a later series. Its first reply placed it **+2.6834 s** ahead of Windows, bounded between +2.6530 and +2.7137 s. One current IPv4 endpoint for each of the four numbered NTP Pool names also agreed to within their transit uncertainty. This comparison establishes what those peers served around 14:39 Windows UTC. Their current replies do not establish what any peer reported during an earlier Windows synchronization. [Pool and previous-peer exchanges](pool/packets.tsv) · [Pool addresses](pool/meta.json) · [Supplementary statistics](pool/summary.json)

## Measurement

T1 and T4 are Windows UTC read around sending and receiving the packet. T2 and T3 are the server's receive and transmit timestamps. A connected UDP socket selects the peer, and the response must echo the request timestamp. The collector checks server mode, version, leap status, stratum, complete timestamps and their ordering. It retains each reply's bytes and uses the Windows performance counter to check local elapsed time. Across the primary capture, the send-side Windows UTC minus QPC values spanned 29.2 µs.

The direction is **server minus Windows**. The offset estimate is `((T2 − T1) + (T3 − T4)) / 2`. With clocks running steadily during one exchange and nonnegative travel times, `T3 − T4` supplies a lower bound and `T2 − T1` an upper bound. Subtracting the server processing time from the local round trip yields the width of this interval. UTC and server timestamp columns use Unix epoch nanoseconds. QPC columns use the local counter epoch. [NTPv4 timestamp equations](https://www.rfc-editor.org/rfc/rfc5905#section-8) · [Windows clock APIs](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps)

From the project directory in Windows PowerShell, use a fresh path for each capture.

```powershell
python -B trace/windows-ntp.py results-new/network
python -B trace/windows-ntp.py results-new/network/pool --pool --previous-ip 2402:1f00:8300:821::123 --rounds 3 --interval 16
```
