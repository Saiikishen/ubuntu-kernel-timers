# One-second sleep groups and the final virtual timer

Lateness in milliseconds per sleep. Each original group contains ten sleeps. The host-deadline estimate translates the final programmed WSL MONOTONIC deadline to RAW using host clock samples. It subtracts the guest-requested final countdown and adds the signed difference between the guest's clock-event target and the sleep's estimated deadline. A reprogrammed hardware timer can target a deadline earlier than the application's sleep. Translation uses the programmed deadline independently of the observed firing time.

| Guest clock / mode | Source mean | Timers matched | Guest inner mean, matched | Host-deadline estimate, matched | Reconstructed full source mean | Same adjtimex settings around final timer | Observed / tick-predicted mean on this subset |
|---|---:|---:|---:|---:|---:|---:|---|
| CLOCK_REALTIME relative | 56.521 | 10 | 56.271 | 55.939 | 56.190 | 8 | 68.873 / 68.529 |
| CLOCK_MONOTONIC relative | 64.538 | 10 | 64.295 | 64.030 | 64.273 | 8 | 79.549 / 79.275 |
| CLOCK_BOOTTIME relative | 50.564 | 10 | 50.218 | 49.672 | 50.018 | 7 | 68.146 / 67.562 |
| CLOCK_REALTIME_ALARM relative | 60.117 | 10 | 59.776 | 59.422 | 59.764 | 9 | 65.992 / 65.621 |
| CLOCK_BOOTTIME_ALARM relative | 30.252 | 10 | 29.924 | 29.533 | 29.861 | 8 | 23.739 / 23.358 |
| CLOCK_BOOTTIME_ALARM absolute | 49.268 | 10 | 49.268 | 48.817 | 48.817 | 7 | 66.921 / 66.407 |
| CLOCK_TAI relative | 21.848 | 10 | 21.567 | 21.295 | 21.576 | 8 | 25.137 / 24.855 |
| CLOCK_TAI absolute | 27.081 | 10 | 27.081 | 26.823 | 26.823 | 7 | 35.296 / 35.038 |

## Clock-rate prediction for the active host timer

The programmed host timer duration is measured in WSL MONOTONIC. Dividing it by the rate implied by the sampled tick and frequency predicts the duration on WSL RAW. The table compares this prediction against the directly observed arm-to-fire RAW interval. Times are milliseconds.

| Sampled tick (µs) | Active timers with stable settings | Median absolute prediction error (ms) | Maximum absolute prediction error (ms) |
|---:|---:|---:|---:|
| 9167 | 55 | 0.012 | 0.059 |
| 9803 | 7 | 0.016 | 0.027 |

A reconstructed full source mean requires all ten final timers. For relative groups it includes the independently measured original batch overhead. For the settings-based check, the final countdown's expected RAW elapsed time is its programmed WSL MONOTONIC duration divided by the rate implied by sampled tick and fine frequency. The same signed deadline offset is applied. This uses at least two interior sampling points with matching surrounding observations no more than 250 ms apart. Within the sampling gaps an unobserved setting change remains possible. The host-deadline method also handles observed changes by local interpolation. Both estimates retain uncertainty from sampling, guest marker overhead and sub-millisecond delivery/scheduling.

[Timing for every matched timer](nsleep-tick-countdowns.tsv) · [Group-level data](nsleep-countdown-groups.tsv)
