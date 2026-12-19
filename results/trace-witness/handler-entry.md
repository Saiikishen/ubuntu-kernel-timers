# Shared-memory handler-entry observations

Each signal handler publishes its ordinal in an aligned shared-memory word before reading the guest clock or writing the I/O-port marker. WSL timestamps the last poll that saw the old ordinal and the first poll that saw the new one using CLOCK_MONOTONIC_RAW. The deadline for sample n is the host arming interval plus n seconds. The guest and host clock origins need no synchronization.

The table gives bounds in milliseconds. Each median and maximum uses both ends of the per-wake uncertainty intervals. A host store is classified late when its entire interval is at least 40 ms, within when its entire interval is below 40 ms, and unresolved otherwise.

| Clock | Boot | Wakes | Host median | Host maximum | Host late / within / unresolved | Guest late | Both late | Guest late, host within | Host late, guest within |
|---|---:|---:|---|---|---|---:|---:|---:|---:|
| kvm-clock | 1 | 15 | [24.865, 25.612] | [90.348, 91.188] | 4 / 11 / 0 | 4 | 4 | 0 | 0 |
| kvm-clock | 2 | 15 | [65.070, 65.881] | [87.815, 88.622] | 8 / 7 / 0 | 8 | 8 | 0 | 0 |
| kvm-clock | 3 | 15 | [24.361, 25.126] | [88.215, 88.951] | 3 / 12 / 0 | 3 | 3 | 0 | 0 |
| hpet | 1 | 15 | [727.136, 727.947] | [1364.067, 1364.982] | 15 / 0 / 0 | 0 | 0 | 0 | 15 |
| hpet | 2 | 15 | [551.249, 552.343] | [1187.280, 1188.358] | 13 / 2 / 0 | 0 | 0 | 0 | 13 |
| hpet | 3 | 15 | [726.880, 728.249] | [1363.695, 1364.876] | 15 / 0 / 0 | 0 | 0 | 0 | 15 |

## Stage timing and observer resolution

Each stage is in guest monotonic milliseconds (median / maximum). The expiry event records the kernel invoking the timer callback. The wakeup event marks the task runnable; the scheduler switch selects the task to run. A partial count marks samples with an unambiguous stage join.

| Clock | Deadline to expiry | Expiry to waking | Waking to runnable | Runnable to switch | Switch to handler read | Max host store polling interval | Max arming uncertainty |
|---|---|---|---|---|---|---:|---:|
| kvm-clock | 29.875 / 90.242 | 0.026 / 0.136 | 0.010 / 0.084 | 0.055 / 0.125 | 0.081 / 0.710 | 0.890 | 0.170 |
| hpet | 0.193 / 0.481 | 0.032 / 0.112 | 0.022 / 0.074 | 0.123 / 0.802 | 0.134 / 0.694 | 0.851 | 0.578 |

The store is an early observable point in userspace. It follows signal delivery and the handler's entry instructions. Store visibility and polling are observed on the same physical host as WSL and the guest. The Windows QPC socket receipt and QEMU write are later events on the port-marker path. A wide polling interval limits what can be inferred about the corresponding wake. The per-wake TSV includes both independent marker estimates and the difference between the guest read and the shared-store lateness bounds.

## Guest clock progress between calibration markers

For each of 16 marker pairs spanning the run, guest MONOTONIC and WSL RAW bracket the same synchronous I/O operation at both ends. The envelope covers all paired bounds. At matched elapsed rates one WSL RAW second corresponds to 1,000 guest ms. These intervals overlap. They do not estimate the rate at a particular expiry.

Windows QPC times receipt of the same bytes. Its envelope includes local queue arrival uncertainty. Unequal transport delays at the two ends can also change that ratio. The Windows column is an external consistency check.

| Clock | Boot | Guest elapsed ms per WSL RAW second | Windows local-arrival ms per WSL RAW second | Windows pairs |
|---|---:|---|---|---:|
| kvm-clock | 1 | [999.970, 1000.037] | [999.587, 1000.419] | 16/16 |
| kvm-clock | 2 | [999.968, 1000.030] | [999.590, 1000.410] | 16/16 |
| kvm-clock | 3 | [999.975, 1000.038] | [999.595, 1000.395] | 16/16 |
| hpet | 1 | [916.638, 916.712] | [999.567, 1000.723] | 16/16 |
| hpet | 2 | [926.594, 927.066] | [999.581, 1000.562] | 16/16 |
| hpet | 3 | [916.628, 916.705] | [999.582, 1000.464] | 16/16 |
