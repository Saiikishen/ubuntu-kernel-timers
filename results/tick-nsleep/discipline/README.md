# Who wrote the WSL clock tick?

The WSL kernel recorded **`chronyd`, kernel task ID 259**, submitting both a tick and fine frequency correction in the same `ADJ_TICK | ADJ_FREQUENCY` request (mode `0x4002`). The next timekeeping recalculation on that task read back the requested kernel tick.

Across 720 seconds of passive capture, all 176 recorded tick writes came from this task. Seven directly changed 10,000 to 9,167 µs. All 6,579 read-only samples with an unambiguous preceding kernel event agreed with its tick. The kernel reported zero trace-buffer loss. The 21 other recalculations, attributed to `systemd-timesyn` in the trace, retained the preceding tick. [All tick writes](tick-writes.tsv) · [Trace statistics](stats.txt)

| WSL raw seconds since boot | Observation |
|---:|---|
| 246.482230 | The kernel applied chronyd's request for 10,000 µs per tick. |
| 246.531 and 246.631 | Independent read-only queries returned 10,000 µs. |
| 246.677039 | A second request from chronyd retained 10,000 µs. |
| 246.677044 | Chronyd requested 9,167 µs with frequency −2,184,533 scaled ppm. The kernel applied 9,167 µs in the same displayed microsecond. |
| 246.737 | The independent query returned 9,167 µs and the new frequency. |

That exact example came just after the first guest trial ended. The same writer made 20 recorded tick requests during the first trial's 80 measured one-second sleep calls. For example, during `CLOCK_MONOTONIC` relative iteration 1 it briefly requested 9,504 µs and then restored 9,167 µs seven microseconds later. Both events fell inside the active KVM timer countdown. The observed sleep excess was 91.175 ms. The tick-based estimate was 90.937 ms, reflecting the much slower clock for almost the entire countdown. [Same-boot writes joined to individual sleeps](../kvm-clock/rep1/writer-during-sleep.tsv) · [Matched host countdowns](../kvm-clock/rep1/nsleep-tick-countdowns.tsv)

The two probes observed the validated kernel copy of the request at `__do_adjtimex` and the value of `tick_usec` consumed at `ntp_update_frequency`. Recalculations can also occur for other reasons. The analysis credits the writer only when the request, task and applied tick match. Timestamps use WSL `mono_raw`. The sampler brackets each read-only `adjtimex(modes=0)` query with RAW timestamps. [Kernel events](adjustments.txt) · [Verified writes](tick-writes.tsv) · [Sampled tick values](samples.tsv)

The installed WSL 2.6.3 time-sync agent starts chronyd with the Hyper-V PTP clock as its source. In this boot `chronyc sources` selected `PHC0`, `/sys/class/ptp/ptp0/clock_name` reported `hyperv`, and `chronyc tracking` reported the WSL system clock **1.35 s fast** at the instant queried. Slowing the local clock lets that positive offset shrink. The snapshots do not establish what caused the original offset. [Daemon status](chrony-status.txt) · [Microsoft's matching startup code](https://github.com/microsoft/WSL/blob/2.6.3/src/linux/init/main.cpp#L3775-L3827)

At 100 user ticks per nominal second, the coarse tick contributes 916.7 ms per second. The fine correction of about −33.333 ppm brings that to about **916.667 ms**. This rate matches the documented chrony 4.1 default maximum slew magnitude of one twelfth. [Chrony 4.1 manual](https://chrony-project.org/doc/4.1/chrony.conf.html#maxslewrate)
