# Comparing the immediate KVM host

The five completed guest boots here test whether the custom guest's large one-shot delays persisted when Ubuntu's generic kernel ran KVM. **All boots used the same Windows machine.** The nested experiment retains WSL2 as the outer Linux host. A machine booted directly into Linux remains untested.

| Path | Workload | Failures | Evidence |
| --- | --- | --- | --- |
| WSL2 → guests | One-shot pair | Stock 0/12, custom 9/12 | [Report](wsl-control/report.md) · [Measurements](wsl-control/report.json) |
| WSL2 → Ubuntu → guests | One-shot pair | Stock 3/12, custom 0/12 | [Report](paired-ubuntu/report.md) · [Measurements](paired-ubuntu/report.json) |
| WSL2 → Ubuntu → stock guest | Sleep latency | INCONCLUSIVE. The probe failed 1/59 groups, including 1/11 one-second groups | [Report](ubuntu-sleep/report.md) · [Individual sleeps](ubuntu-sleep/01-nsleep-baseline/nsleep-clock-samples.tsv) |

Open [index.html](index.html) locally in a browser. The comparison includes the earlier [WSL one-shot pair 07](../oneshot/07) and the [stock sleep control](../tick-nsleep/controls/default). The two new pairs add 48 measurements. The earlier pair contributes the other 24 shown in the chart.

## What changed

The immediate KVM host was either WSL2 `6.6.87.2-microsoft-standard-WSL2` or Ubuntu `6.8.0-155-generic` inside WSL2. The nested Ubuntu VM used six vCPUs, 4 GiB of memory, the host CPU model and no network interface or persistent disk. Each test guest used two vCPUs, 1 GiB of memory and `kvm-clock`. Both one-shot guests used the host CPU model and COM2 markers. The stock sleep guest used Nehalem-v1 and port 0xe9 markers. The custom kernel has `CONFIG_X86_IOPL_IOPERM` disabled, so it cannot use that sleep probe.

TimerLab checked the guest kernel, image, probe, QEMU and timestamp shim hashes against the earlier controls. The [baseline manifest](paired-ubuntu/01-oneshot-baseline/host-manifest.txt) and [custom manifest](paired-ubuntu/01-oneshot-custom/host-manifest.txt) record the VM arguments. Matching the CPU model name does not ensure identical exposed CPU features across virtualization layers.

## Reading the evidence

- **One-shot timers** fail at 40 ms of excess or more. In the direct WSL2 pair, all nine custom failures occurred while host MONOTONIC advanced at 916.554–950.740 ms per RAW second. The three passing waits ran at approximately 1,000 ms per RAW second or faster. In the nested pair the immediate host stayed near 1,000 ms per RAW second. Its three stock misses all involved alarm clocks. No KVM event trace was taken in these runs, so individual causes remain unassigned.
- **Paired launches** shared a host. Five of 12 matching outer marker windows overlapped in direct WSL2 and none overlapped in nested Ubuntu. These markers enclose the guest clock reads, so they can establish a pass but cannot establish a miss or simultaneous waits. RAW confirmed 15 of 24 direct guest verdicts and 19 of 24 nested verdicts, all passes. Two nested guest passes remained unresolved because the longer marker windows exceeded the limit.
- **Sleep groups** fail above 40 ms of mean excess. Ten relative `CLOCK_BOOTTIME_ALARM` calls averaged 34.084 ms late individually. Two exceeded 40 ms. The full loop averaged 40.197 ms late. The two guest marker brackets averaged 6.069 ms combined per call. Subtracting those intervals gives 34.128 ms, so the result is inconclusive. The two QEMU port logfile writes averaged only 0.132 ms combined. Guest brackets can also include VM exits, emulation and scheduling. An uninstrumented run would be needed to measure the effect of removing the markers.

## Verify offline

From the repository root, use Python 3.10 or newer. Each analysis writes to a fresh directory and keeps the recorded inputs intact.

```sh
python timerlab.py analyze results/linux-kvm/wsl-control
python timerlab.py analyze results/linux-kvm/paired-ubuntu
python timerlab.py analyze results/linux-kvm/ubuntu-sleep
python -B -m unittest discover -s tests -p test_linux_study.py -v
python -B scripts/build-linux-view.py --check
```

The tests re-extract all five guest serial archives and compare the recomputed JSON with these reports. To rebuild the study's HTML from the published reports, run `python -B scripts/build-linux-view.py` without `--check`. [Linux host setup and live experiments](../../LINUX.md)

## Capture and recovery notes

The first nested pair exceeded the original 265-second timeout. Its [console log](incomplete-pair.log) is diagnostic only. Both guests finished on the retry. The [paired host log](paired-ubuntu/outer-console.log) also includes a subsequent unsuccessful attempt to run the sleep probe on both kernels. Only the separate stock-only capture enters the sleep analysis.

During sleep result export, the [guest console](ubuntu-sleep/01-nsleep-baseline/serial.log) reported a watchdog warning at 199 seconds, after the last measured sleep at 151 seconds. The reader removed the interleaved diagnostic and checked gzip CRC and size. See the [recovery record](ubuntu-sleep/01-nsleep-baseline/archive-recovery.txt). The last host marker was at about 169 seconds, and [host watchdog warnings](ubuntu-sleep/outer-console.log) started at 245 seconds during export. Both transferred archives passed SHA-256 verification. This establishes transfer integrity. The warnings still warrant caution when interpreting a nested timing experiment.

The outer consoles preserve the development launcher output. The final reports were regenerated after export with the WSL references available. Temporary PID paths, empty sampler logs, local launcher paths and duplicate transport archives are omitted.

## Optional nested experiment

The [experiment helper](../../experiments/nested-linux/capture.sh) packages the original AMD WSL2 lab into a temporary Ubuntu host. This is specific to Ubuntu 24.04 with Python 3.12, nested SVM, the prepared 6.8.0-155-generic modules, a local QEMU build and its firmware under `~/qemu-dev/build/qemu-bundle/usr/local/share/qemu`. It needs an ordinary account with KVM access. Its guest init script runs only as PID 1 in the disposable host. The main Linux backend has no dependency on this helper.

```bash
bash experiments/nested-linux/capture.sh oneshot --pack-only
bash experiments/nested-linux/capture.sh oneshot
bash experiments/nested-linux/capture.sh nsleep
python3 timerlab.py run --host linux --allow-wsl --workload oneshot --compare
```

The helper runs each workload in a separate VM and verifies the serial transfer before replaying it. The direct WSL2 control runs after both VMs exit. To measure an independent Linux host, follow [LINUX.md](../../LINUX.md) on that machine instead.
