# One-second sleep groups and the final virtual timer

Lateness in milliseconds per sleep. Each original group contains ten sleeps. The host-deadline estimate translates the final programmed WSL MONOTONIC deadline to RAW using host clock samples. It subtracts the guest-requested final countdown and adds the signed difference between the guest's clock-event target and the sleep's estimated deadline. A reprogrammed hardware timer can target a deadline earlier than the application's sleep. Translation uses the programmed deadline independently of the observed firing time.

| Guest clock / mode | Source mean | Timers matched | Guest inner mean, matched | Host-deadline estimate, matched | Reconstructed full source mean | Same adjtimex settings around final timer | Observed / tick-predicted mean on this subset |
|---|---:|---:|---:|---:|---:|---:|---|
| CLOCK_REALTIME relative | 28.069 | 10 | 27.770 | 27.491 | 27.790 | 7 | 37.350 / 37.037 |
| CLOCK_REALTIME absolute | 37.699 | 10 | 37.699 | 37.115 | 37.115 | 8 | 45.308 / 44.637 |
| CLOCK_MONOTONIC relative | 47.752 | 10 | 47.396 | 47.062 | 47.418 | 8 | 57.478 / 57.116 |
| CLOCK_BOOTTIME relative | 51.186 | 10 | 50.779 | 50.493 | 50.900 | 7 | 69.503 / 69.200 |
| CLOCK_REALTIME_ALARM relative | 54.108 | 10 | 53.747 | 53.432 | 53.794 | 9 | 58.879 / 58.553 |
| CLOCK_BOOTTIME_ALARM relative | 49.555 | 10 | 49.275 | 48.706 | 48.986 | 9 | 49.145 / 48.588 |
| CLOCK_TAI relative | 57.419 | 10 | 57.071 | 56.617 | 56.965 | 9 | 63.131 / 62.648 |

## Clock-rate prediction for the active host timer

The programmed host timer duration is measured in WSL MONOTONIC. Dividing it by the rate implied by the sampled tick and frequency predicts the duration on WSL RAW. The table compares this prediction against the directly observed arm-to-fire RAW interval. Times are milliseconds.

| Sampled tick (µs) | Active timers with stable settings | Median absolute prediction error (ms) | Maximum absolute prediction error (ms) |
|---:|---:|---:|---:|
| 10000 | 2 | 0.030 | 0.031 |
| 9167 | 41 | 0.011 | 0.026 |
| 9212 | 7 | 0.011 | 0.021 |
| 9270 | 7 | 0.010 | 0.028 |

A reconstructed full source mean requires all ten final timers. For relative groups it includes the independently measured original batch overhead. For the settings-based check, the final countdown's expected RAW elapsed time is its programmed WSL MONOTONIC duration divided by the rate implied by sampled tick and fine frequency. The same signed deadline offset is applied. This uses at least two interior sampling points with matching surrounding observations no more than 250 ms apart. Within the sampling gaps an unobserved setting change remains possible. The host-deadline method also handles observed changes by local interpolation. Both estimates retain uncertainty from sampling, guest marker overhead and sub-millisecond delivery/scheduling.

[Timing for every matched timer](nsleep-tick-countdowns.tsv) · [Group-level data](nsleep-countdown-groups.tsv)
