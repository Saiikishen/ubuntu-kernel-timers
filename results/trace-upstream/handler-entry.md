# Shared-memory handler-entry observations

Each signal handler publishes its ordinal in an aligned shared-memory word before reading the guest clock or writing the I/O-port marker. WSL timestamps the last poll that saw the old ordinal and the first poll that saw the new one using CLOCK_MONOTONIC_RAW. The deadline for sample n is the host arming interval plus n seconds. The guest and host clock origins need no synchronization.

The table gives bounds in milliseconds. Each median and maximum uses both ends of the per-wake uncertainty intervals. A host store is classified late when its entire interval is at least 40 ms, within when its entire interval is below 40 ms, and unresolved otherwise.

| Clock | Boot | Wakes | Host median | Host maximum | Host late / within / unresolved | Guest late | Both late | Guest late, host within | Host late, guest within |
|---|---:|---:|---|---|---|---:|---:|---:|---:|
| kvm-clock | 1 | 5 | [72.315, 73.082] | [90.646, 91.401] | 4 / 1 / 0 | 4 | 4 | 0 | 0 |
| kvm-clock | 2 | 5 | [71.856, 72.572] | [75.943, 76.679] | 4 / 1 / 0 | 4 | 4 | 0 | 0 |
| kvm-clock | 3 | 5 | [89.629, 90.496] | [90.526, 91.374] | 3 / 2 / 0 | 3 | 3 | 0 | 0 |
| hpet | 1 | 5 | [0.403, 1.307] | [144.738, 145.644] | 2 / 3 / 0 | 0 | 0 | 0 | 2 |
| hpet | 2 | 5 | [273.105, 273.862] | [360.419, 361.170] | 5 / 0 / 0 | 0 | 0 | 0 | 5 |
| hpet | 3 | 5 | [273.167, 273.883] | [454.766, 455.451] | 5 / 0 / 0 | 0 | 0 | 0 | 5 |

## Instrumented upstream case

The unpinned upstream CLOCK_MONOTONIC relative periodic scenario reports five signals. Its original start timestamp and handler reads reproduce the source maximum and early-fire verdict printed by this case. The upstream verdict applies to the selected case only.

| Clock | Boot | Upstream maximum, ms | Fired early | Upstream case verdict |
|---|---:|---:|---|---|
| kvm-clock | 1 | 91.178 | no | FAIL |
| kvm-clock | 2 | 76.042 | no | FAIL |
| kvm-clock | 3 | 91.251 | no | FAIL |
| hpet | 1 | 1.151 | no | PASS |
| hpet | 2 | 0.745 | no | PASS |
| hpet | 3 | 0.671 | no | PASS |

## Stage timing and observer resolution

Each stage is in guest monotonic milliseconds (median / maximum). The expiry event records the kernel invoking the timer callback. The wakeup event marks the task runnable; the scheduler switch selects the task to run. A partial count marks samples with an unambiguous stage join.

| Clock | Deadline to expiry | Expiry to waking | Waking to runnable | Runnable to switch | Switch to handler read | Max host store polling interval | Max arming uncertainty |
|---|---|---|---|---|---|---:|---:|
| kvm-clock | 72.622 / 91.088 | 0.033 / 0.070 | 0.010 / 0.023 | 0.037 / 0.150 | 0.088 / 0.239 | 0.752 | 0.130 |
| hpet | 0.205 / 0.494 | 0.029 / 0.157 | 0.025 / 0.086 | 0.063 / 0.159 | 0.200 / 0.607 | 0.791 | 0.280 |

The store is an early observable point in userspace. It follows signal delivery and the handler's entry instructions. Store visibility and polling are observed on the same physical host as WSL and the guest. The Windows QPC socket receipt and QEMU write are later events on the port-marker path. A wide polling interval limits what can be inferred about the corresponding wake. The per-wake TSV includes both independent marker estimates and the difference between the guest read and the shared-store lateness bounds.

## Guest clock progress between calibration markers

For each of 16 marker pairs spanning the run, guest MONOTONIC and WSL RAW bracket the same synchronous I/O operation at both ends. The envelope covers all paired bounds. At matched elapsed rates one WSL RAW second corresponds to 1,000 guest ms. These intervals overlap. They do not estimate the rate at a particular expiry.

Windows QPC times receipt of the same bytes. Its envelope includes local queue arrival uncertainty. Unequal transport delays at the two ends can also change that ratio. The Windows column is an external consistency check.

| Clock | Boot | Guest elapsed ms per WSL RAW second | Windows local-arrival ms per WSL RAW second | Windows pairs |
|---|---:|---|---|---:|
| kvm-clock | 1 | [999.929, 1000.103] | [998.830, 1001.200] | 16/16 |
| kvm-clock | 2 | [999.960, 1000.074] | [998.899, 1001.093] | 16/16 |
| kvm-clock | 3 | [999.955, 1000.047] | [998.110, 1001.388] | 16/16 |
| hpet | 1 | [970.879, 972.462] | [998.730, 1001.197] | 16/16 |
| hpet | 2 | [932.510, 932.801] | [998.861, 1001.103] | 16/16 |
| hpet | 3 | [916.612, 916.716] | [998.923, 1001.764] | 16/16 |
