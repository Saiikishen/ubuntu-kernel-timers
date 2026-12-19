"""Recover first-sync evidence from WSL journals and archived Windows brackets."""
import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess


def journal(*args):
    data = subprocess.check_output(["journalctl", "--no-pager", "-o", "json", *args], text=True)
    return [json.loads(s) for s in data.splitlines() if s]


def write(path, columns, rows):
    with path.open("w", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(columns.split())
        w.writerows(rows)


def utc(microseconds):
    return datetime.fromtimestamp(microseconds / 1e6, timezone.utc).isoformat(timespec="microseconds")


def collect(output):
    boots = json.loads(subprocess.check_output(["journalctl", "--list-boots", "-o", "json"]))
    write(output / "retained-boots.tsv", "boot journal_first_utc journal_last_utc",
          [(b["boot_id"], utc(b["first_entry"]), utc(b["last_entry"])) for b in boots])
    rows = []
    for boot in boots:
        bid = boot["boot_id"]
        entries = journal("-b", bid, "--output-fields=MESSAGE,_SOURCE_MONOTONIC_TIMESTAMP,MONOTONIC_USEC,REALTIME_USEC,_SYSTEMD_INVOCATION_ID,_COMM",
                          "-g", "setting system clock to|Initial clock synchronization|Contacted time server")
        rtc = {}
        sources = {}
        syncs = []
        for e in entries:
            msg = e["MESSAGE"]
            m = re.fullmatch(r"rtc_cmos .* setting system clock to .* UTC \((\d+)\)", msg)
            if m and "_SOURCE_MONOTONIC_TIMESTAMP" in e:
                rtc[int(e["_SOURCE_MONOTONIC_TIMESTAMP"])] = int(m[1])
            if e.get("_COMM") != "systemd-timesyn":
                continue
            if msg.startswith("Contacted time server") and "(ntp.ubuntu.com)" in msg:
                sources.setdefault(e.get("_SYSTEMD_INVOCATION_ID"), []).append(int(e["__MONOTONIC_TIMESTAMP"]))
            if msg.startswith("Initial clock synchronization") and "REALTIME_USEC" in e:
                syncs.append(e)
        if not syncs:
            continue
        e = min(syncs, key=lambda e: int(e["MONOTONIC_USEC"]))
        mono = int(e["MONOTONIC_USEC"])
        target = int(e["REALTIME_USEC"])
        nearby = journal("-b", bid, "--output-fields=__MONOTONIC_TIMESTAMP,__REALTIME_TIMESTAMP",
                         "--since", f"@{target // 10**6 - 12}", "--until", f"@{target // 10**6 + 12}")
        prev = max(((int(n["__MONOTONIC_TIMESTAMP"]), int(n["__REALTIME_TIMESTAMP"]))
                    for n in nearby if int(n["__MONOTONIC_TIMESTAMP"]) < mono), default=None)
        observed = target - mono - (prev[1] - prev[0]) if prev else None
        # The recorded kernel message has second-resolution RTC time. The
        # tagged driver installs that integer second plus a half second.
        if len(rtc) == 1:
            rtc_mono, rtc_sec = next(iter(rtc.items()))
            vs_rtc = target - ((rtc_sec * 10**6 + 500000) + (mono - rtc_mono))
        else:
            rtc_mono = rtc_sec = vs_rtc = None
        contact_times = sources.get(e.get("_SYSTEMD_INVOCATION_ID"), [])
        ubuntu = bool(e.get("_SYSTEMD_INVOCATION_ID") and any(abs(t - mono) < 100000 for t in contact_times))
        rows.append((bid, utc(target), mono, target, "ntp.ubuntu.com" if ubuntu else "unconfirmed",
                     *(prev or (None, None)), mono - prev[0] if prev else None, observed,
                     rtc_mono, rtc_sec, vs_rtc))
    write(output / "first-sync.tsv", "boot estimated_ntp_utc sync_mono_us sync_target_us source prior_receipt_mono_us prior_receipt_real_us prior_age_us network_minus_wsl_us rtc_log_source_mono_us rtc_whole_unix_s network_minus_projected_rtc_mid_us", rows)


def tsv(path):
    with path.open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def archived(output, archive):
    steps = tsv(archive / "joined-steps.tsv")
    windows = [{k: int(v) for k, v in r.items()} for r in tsv(archive / "windows/samples.tsv")]
    boot = json.loads((archive / "ntp/meta.json").read_text())["boot_id"]
    if boot != json.loads((archive / "windows/meta.json").read_text())["wsl_boot_id"]:
        raise ValueError("NTP and Windows captures use different WSL boots")
    if "boot_id=" + boot not in (archive / "step-events/host.txt").read_text().splitlines():
        raise ValueError("Kernel trace does not match the NTP boot")
    packets = {r["packet"]: tuple(int(r[k]) for k in ("t1_local_tx_us", "t2_server_rx_us", "t3_server_tx_us"))
               for r in tsv(archive / "ntp/packets.tsv") if r["ignored"] == "0"}
    first = json.loads((archive / "ntp/first-status.txt").read_text().splitlines()[-1])["data"]
    packets[str(first[13])] = tuple(first[8:11])
    result = []
    for s in steps:
        if s["ntp_packet"] not in packets:
            continue
        t1, t2, t3 = packets[s["ntp_packet"]]
        start, end = int(s["raw_start_ns"]), int(s["raw_end_ns"])
        # Before the Linux packet transmit on this WSL wall-time segment.
        before = [w for w in windows if start-2*10**9 < w["raw_after_ns"] < start
                  and w["real_ns"] < t1 * 1000]
        after = [w for w in windows if end < w["raw_before_ns"] < end + 10**9]
        if not before or not after:
            continue
        a, b = before[-1], after[0]
        if any(a["raw_before_ns"] <= int(other["raw_start_ns"]) <= b["raw_after_ns"]
               for other in steps if other != s):
            raise ValueError("Another clock step in this packet bracket")
        # The Windows send must precede server receive and the Windows reply
        # must follow server transmit. Padding includes both IPC and NTP delay.
        low = t3 * 1000 - b["win_after_ns"]
        high = t2 * 1000 - a["win_before_ns"]
        if low > high:
            raise ValueError("reversed offset bracket")
        result.append((s["ntp_packet"], utc(t2), start, end, a["seq"], b["seq"],
                       a["win_before_ns"], b["win_after_ns"], t2, t3, low, high))
    write(output / "archived-brackets.tsv", "packet server_receive_utc step_start_raw_ns step_end_raw_ns earlier_windows_seq later_windows_seq windows_utc_before_ns windows_utc_after_ns server_receive_us server_transmit_us network_minus_windows_lower_ns network_minus_windows_upper_ns", result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--archive", type=Path, help="Read a completed clock-offset experiment instead of the WSL journal")
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    if a.archive:
        archived(a.output, a.archive)
    else:
        collect(a.output)
