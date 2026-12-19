# One-second sleep groups and the final virtual timer

Lateness in milliseconds per sleep. Each original group contains ten sleeps. The host-deadline estimate translates the final programmed WSL MONOTONIC deadline to RAW using host clock samples. It subtracts the guest-requested final countdown and adds the signed difference between the guest's clock-event target and the sleep's estimated deadline. A reprogrammed hardware timer can target a deadline earlier than the application's sleep. Translation uses the programmed deadline independently of the observed firing time.

| Guest clock / mode | Source mean | Timers matched | Guest inner mean, matched | Host-deadline estimate, matched | Reconstructed full source mean | Same adjtimex settings around final timer | Observed / tick-predicted mean on this subset |
|---|---:|---:|---:|---:|---:|---:|---|
| CLOCK_REALTIME relative | 32.736 | 10 | 32.420 | 30.846 | 31.163 | 8 | 38.709 / 36.842 |
| CLOCK_REALTIME absolute | 57.365 | 10 | 57.365 | 57.106 | 57.106 | 9 | 62.784 / 62.514 |
| CLOCK_MONOTONIC relative | 41.264 | 10 | 40.958 | 40.684 | 40.990 | 9 | 45.411 / 45.144 |
| CLOCK_BOOTTIME relative | 39.041 | 10 | 38.658 | 38.356 | 38.739 | 9 | 42.024 / 41.706 |
| CLOCK_BOOTTIME absolute | 56.381 | 10 | 56.381 | 56.211 | 56.211 | 9 | 61.893 / 61.721 |
| CLOCK_REALTIME_ALARM relative | 44.823 | 10 | 44.529 | 44.260 | 44.553 | 9 | 48.722 / 48.450 |
| CLOCK_BOOTTIME_ALARM relative | 36.453 | 10 | 36.204 | 36.001 | 36.250 | 7 | 48.683 / 48.510 |
| CLOCK_BOOTTIME_ALARM absolute | 53.010 | 10 | 53.010 | 52.724 | 52.724 | 9 | 57.876 / 57.578 |
| CLOCK_TAI relative | 45.393 | 10 | 45.119 | 44.950 | 45.224 | 7 | 55.103 / 54.947 |

## Clock-rate prediction for the active host timer

The programmed host timer duration is measured in WSL MONOTONIC. Dividing it by the rate implied by the sampled tick and frequency predicts the duration on WSL RAW. The table compares this prediction against the directly observed arm-to-fire RAW interval. Times are milliseconds.

| Sampled tick (µs) | Active timers with stable settings | Median absolute prediction error (ms) | Maximum absolute prediction error (ms) |
|---:|---:|---:|---:|
| 9167 | 76 | 0.012 | 0.232 |

A reconstructed full source mean requires all ten final timers. For relative groups it includes the independently measured original batch overhead. For the settings-based check, the final countdown's expected RAW elapsed time is its programmed WSL MONOTONIC duration divided by the rate implied by sampled tick and fine frequency. The same signed deadline offset is applied. This uses at least two interior sampling points with matching surrounding observations no more than 250 ms apart. Within the sampling gaps an unobserved setting change remains possible. The host-deadline method also handles observed changes by local interpolation. Both estimates retain uncertainty from sampling, guest marker overhead and sub-millisecond delivery/scheduling.

[Timing for every matched timer](nsleep-tick-countdowns.tsv) · [Group-level data](nsleep-countdown-groups.tsv)
