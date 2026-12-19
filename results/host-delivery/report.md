# Virtual timer delivery under kvm-clock

Each row is a signal in the instrumented Ubuntu one-second periodic selftest. The application bounds come from its shared-memory store in WSL RAW time. The callback lateness comes from the guest's monotonic clock.

| Boot | Signal | Guest callback late (ms) | Application late on host (ms) | Programmed interval, WSL MONO (ms) | Arm to firing, WSL RAW (ms) | WSL timer base past expiry (µs) | Runnable wait in late window (µs) | Guest IRQ to callback (µs) |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| kvm-clock/rep1 | 1 | 2.483 | 2.260 to 2.933 | 26.407 | 28.814 | 3.7 | 7.2 | 3.0 |
| kvm-clock/rep1 | 2 | 90.755 | 90.680 to 91.340 | 996.508 | 1087.104 | 1.1 | 5.0 | 3.0 |
| kvm-clock/rep1 | 3 | 70.494 | 70.497 to 71.145 | 773.583 | 843.920 | 6.8 | 11.0 | 4.0 |
| kvm-clock/rep1 | 4 | 84.609 | 84.275 to 84.965 | 928.499 | 1012.929 | 15.6 | 5.0 | 23.0 |
| kvm-clock/rep1 | 5 | 69.671 | 69.355 to 70.026 | 764.521 | 834.029 | 2.6 | 0.0 | 4.0 |
| programmed/rep1 | 1 | 32.089 | 31.631 to 32.282 | 351.830 | 383.834 | 14.5 | 6.0 | 5.0 |
| programmed/rep1 | 2 | 31.371 | 31.492 to 32.147 | 343.775 | 375.039 | 6.5 | 9.0 | 4.0 |
| programmed/rep1 | 3 | 88.101 | 88.090 to 88.750 | 967.858 | 1055.852 | 3.6 | 7.0 | 4.0 |
| programmed/rep1 | 4 | 61.220 | 60.974 to 61.638 | 671.870 | 732.966 | 12.5 | 5.0 | 6.0 |
| programmed/rep1 | 5 | 26.249 | 25.797 to 26.445 | 287.879 | 314.059 | 6.0 | 0.0 | 4.0 |
| programmed/rep2 | 1 | 6.064 | 6.028 to 6.740 | 470.374 | 476.385 | 0.7 | 5.0 | 4.0 |
| programmed/rep2 | 2 | 12.831 | 12.461 to 13.254 | 992.444 | 1005.134 | 10.8 | 8.0 | 6.0 |
| programmed/rep2 | 3 | 10.859 | 10.635 to 11.349 | 844.433 | 855.233 | 11.8 | 7.0 | 6.0 |
| programmed/rep2 | 4 | 12.657 | 12.445 to 13.175 | 988.310 | 1000.952 | 15.6 | 6.0 | 4.0 |
| programmed/rep2 | 5 | 23.189 | 23.089 to 23.797 | 254.392 | 277.527 | 5.3 | 0.0 | 3.0 |
| programmed/rep3 | 1 | 90.748 | 90.511 to 91.173 | 998.024 | 1088.766 | 7.7 | 0.0 | 3.0 |
| programmed/rep3 | 2 | 1.345 | 1.090 to 1.750 | 13.969 | 15.256 | 13.4 | 7.0 | 3.0 |
| programmed/rep3 | 3 | 90.736 | 90.480 to 91.264 | 997.977 | 1088.714 | 7.7 | 0.0 | 3.0 |
| programmed/rep3 | 4 | 8.162 | 8.101 to 8.757 | 89.017 | 97.118 | 5.6 | 5.0 | 3.0 |
| programmed/rep3 | 5 | 39.793 | 39.752 to 40.390 | 437.084 | 476.835 | 12.0 | 3.0 | 4.0 |

The timer columns require a single host LAPIC expiry in the per-signal search window. The RAW interval subtracts the observed host timer arm timestamp from its expiry-entry timestamp. The MONOTONIC interval uses the saved host timer deadline and a locally interpolated MONOTONIC arm time. The timer-base column uses the host kernel's own expiry comparison. Runnable wait covers the conservative overlap from the host deadline to estimated guest callback entry.

## Cross-check against Windows

Median milliseconds per Windows QPC second between paired markers across the five-signal case. Ranges account for the calibration and local receive-queue intervals. Windows forwarding time can vary.

| Boot | Marker pairs | WSL RAW | RAW range | WSL MONO | MONO range |
|---|---:|---:|---|---:|---|
| kvm-clock/rep1 | 16 | 999.984 | [998.743, 1001.130] | 916.652 | [894.086, 954.502] |
| programmed/rep1 | 16 | 1000.006 | [998.370, 1001.146] | 916.672 | [881.765, 942.730] |
| programmed/rep2 | 16 | 1000.013 | [997.205, 1002.167] | 977.310 | [941.374, 1003.956] |
| programmed/rep3 | 16 | 1000.004 | [998.674, 1001.131] | 916.671 | [879.694, 940.778] |
