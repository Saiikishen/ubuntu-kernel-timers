# One-second sleep groups and the final virtual timer

Lateness in milliseconds per sleep. Each original group contains ten sleeps. The host-deadline estimate translates the final programmed WSL MONOTONIC deadline to RAW using host clock samples. It subtracts the guest-requested final countdown and adds the signed difference between the guest's clock-event target and the sleep's estimated deadline. A reprogrammed hardware timer can target a deadline earlier than the application's sleep. Translation uses the programmed deadline independently of the observed firing time.

| Guest clock / mode | Source mean | Timers matched | Guest inner mean, matched | Host-deadline estimate, matched | Reconstructed full source mean | Same adjtimex settings around final timer | Observed / tick-predicted mean on this subset |
|---|---:|---:|---:|---:|---:|---:|---|
| CLOCK_REALTIME relative | 21.457 | 10 | 21.191 | 20.971 | 21.238 | 8 | 25.728 / 25.515 |
| CLOCK_REALTIME absolute | 29.486 | 10 | 29.486 | 29.194 | 29.194 | 7 | 39.230 / 39.035 |
| CLOCK_MONOTONIC relative | 26.203 | 10 | 25.960 | 25.737 | 25.980 | 5 | 33.515 / 33.229 |
| CLOCK_MONOTONIC absolute | 32.589 | 10 | 32.589 | 32.360 | 32.360 | 7 | 43.237 / 43.003 |
| CLOCK_BOOTTIME relative | 38.632 | 10 | 38.289 | 38.083 | 38.426 | 5 | 69.977 / 69.819 |
| CLOCK_BOOTTIME absolute | 43.652 | 10 | 43.652 | 43.411 | 43.411 | 7 | 56.177 / 55.933 |
| CLOCK_REALTIME_ALARM relative | 27.726 | 10 | 27.482 | 27.249 | 27.492 | 8 | 32.738 / 32.492 |
| CLOCK_REALTIME_ALARM absolute | 18.962 | 10 | 18.962 | 18.763 | 18.763 | 6 | 24.058 / 23.877 |
| CLOCK_BOOTTIME_ALARM relative | 31.844 | 10 | 31.524 | 31.229 | 31.549 | 5 | 58.548 / 58.267 |
| CLOCK_BOOTTIME_ALARM absolute | 33.574 | 10 | 33.574 | 33.310 | 33.310 | 7 | 43.952 / 43.644 |
| CLOCK_TAI relative | 69.758 | 10 | 69.462 | 69.239 | 69.536 | 10 | 69.462 / 69.239 |

## Clock-rate prediction for the active host timer

The programmed host timer duration is measured in WSL MONOTONIC. Dividing it by the rate implied by the sampled tick and frequency predicts the duration on WSL RAW. The table compares this prediction against the directly observed arm-to-fire RAW interval. Times are milliseconds.

| Sampled tick (µs) | Active timers with stable settings | Median absolute prediction error (ms) | Maximum absolute prediction error (ms) |
|---:|---:|---:|---:|
| 10000 | 2 | 0.028 | 0.029 |
| 9167 | 73 | 0.012 | 0.330 |

A reconstructed full source mean requires all ten final timers. For relative groups it includes the independently measured original batch overhead. For the settings-based check, the final countdown's expected RAW elapsed time is its programmed WSL MONOTONIC duration divided by the rate implied by sampled tick and fine frequency. The same signed deadline offset is applied. This uses at least two interior sampling points with matching surrounding observations no more than 250 ms apart. Within the sampling gaps an unobserved setting change remains possible. The host-deadline method also handles observed changes by local interpolation. Both estimates retain uncertainty from sampling, guest marker overhead and sub-millisecond delivery/scheduling.

[Timing for every matched timer](nsleep-tick-countdowns.tsv) · [Group-level data](nsleep-countdown-groups.tsv)
