"""Save distinct replies already accepted or seen by Ubuntu's systemd-timesyncd."""
import argparse
import csv
import json
from pathlib import Path
import subprocess
import time


def property_value(name):
    service = "org.freedesktop.timesync1"
    result = subprocess.check_output(
        ["busctl", "--json=short", "get-property", service, "/org/freedesktop/timesync1",
         service + ".Manager", name], text=True, timeout=5)
    return json.loads(result)["data"]


def collect(output, seconds, stop_file=None):
    output.mkdir(parents=True, exist_ok=True)
    raw = lambda: time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    metadata = {"boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                "systemd": subprocess.check_output(["systemd", "--version"], text=True).splitlines()[0]}
    with (output / "meta.json").open("x") as f:
        json.dump(metadata, f, indent=2)
        print(file=f)
    with (output / "packets.tsv").open("x", buffering=1) as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow("read_start_raw_ns read_end_raw_ns server packet ignored stratum t1_local_tx_us t2_server_rx_us t3_server_tx_us t4_local_rx_us offset_us delay_us jitter_us".split())
        end = raw() + round(seconds * 1e9)
        prev = None
        while raw() < end:
            if stop_file and stop_file.exists():
                break
            before = raw()
            msg = property_value("NTPMessage")
            after = raw()
            key = (msg[8], msg[13])
            if key != prev:
                t1, t2, t3, t4 = msg[8:12]
                server = property_value("ServerName")
                writer.writerow([before, after, server, msg[13], int(msg[12]), msg[3],
                                 t1, t2, t3, t4, ((t2-t1) + (t3-t4)) / 2,
                                 (t4-t1) - (t3-t2), msg[14]])
                prev = key
            time.sleep(0.75)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seconds", type=float, default=300)
    parser.add_argument("--stop-file", type=Path)
    args = parser.parse_args()
    collect(args.output, args.seconds, args.stop_file)
