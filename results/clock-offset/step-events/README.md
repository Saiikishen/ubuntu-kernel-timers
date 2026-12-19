# Who changed WSL realtime?

Over 300.026363 seconds of WSL `CLOCK_MONOTONIC_RAW`, Ubuntu's `systemd-timesyncd` made eight successful forward realtime steps. Every step used `ADJ_SETOFFSET` with nanosecond units. The WSL system distribution's `chronyd` made 76 tick/frequency requests during the same interval, including 42 requests for a 9,167 µs tick. That tick count includes repeated writes of the same value. [Kernel events](events.txt) · [Boot and clocksource](host.txt)

| WSL RAW seconds at entry | Forward step, seconds | Kernel return |
|---:|---:|---:|
| 153.677931 | 2.484568357 | 0 |
| 188.876850 | 2.942919254 | 0 |
| 224.062629 | 2.691891908 | 0 |
| 259.194011 | 2.849829435 | 0 |
| 294.261814 | 2.602833032 | 0 |
| 329.320800 | 2.595092535 | 0 |
| 364.332371 | 2.725495815 | 0 |
| 399.735786 | 2.897166728 | 0 |

The entry and return probes bracketed each injection. The subsequent `__do_adjtimex` event had modes 8476, including `ADJ_SETOFFSET` and `ADJ_NANO`, and carried the same seconds and nanoseconds. To identify the writer across PID namespaces, a second observer counted this injection probe only for Ubuntu's service MainPID 168, executable `/usr/lib/systemd/systemd-timesyncd`. The three counter increments coincided with the entries at 259.194011, 294.261814 and 329.320800 seconds. All eight system-wide entries named the same task, PID 1362. [Task-scoped counter](ubuntu-writer.txt)

The Hyper-V driver returned from its time-sync channel callback 60 times. On return we read its published host time and partition reference count, each in 100 ns units. Subtracting the reference count from host time gives the calibration used to convert the running reference counter into PHC time. Successive calibrations changed by −21.1 to +18.9 µs. The full range was 29.1 µs. Callbacks were 5.000–5.017 seconds apart. These samples support stable Hyper-V PHC calibration across the local multi-second steps. The inlined update helper had no standalone probe symbol, so the trace records the published anchor pair and does not contain individual incoming packet flags. [Tagged Microsoft WSL driver](https://github.com/microsoft/WSL2-Linux-Kernel/blob/linux-msft-wsl-6.6.87.2/drivers/hv/hv_util.c#L271-L392)

The Hyper-V clock-setting worker, `do_settimeofday64`, suspend, resume, sleep injection and clocksource notification probes recorded zero events. The ftrace buffers reported zero lost records. The probe-profile observer last polled 12.3 ms before the end marker and reported zero misses for every probe. Unselected timex input fields were omitted from the saved trace. [Per-CPU trace statistics](stats.txt) · [Probe hit/miss counters](probe-profile.tsv)

The earlier 1.352807403-second chrony report came from a different boot. Its Ubuntu journal retains two initial NTP sync messages. Its old kernel trace recorded 21 `systemd-timesyn` clock-discipline recalculations, but its request probe selected only operations that set the tick. The newer trace identifies the writer and step sizes directly on the later boot. [Original boot's clock-related journal](original-boot-journal.tsv) · [Original tick trace](../../tick-nsleep/discipline/adjustments.txt)
