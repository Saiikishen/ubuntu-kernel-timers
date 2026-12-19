"""Align independent Windows clock reads, NTP replies and kernel clock writes."""
import argparse
from bisect import bisect_left
import csv
import importlib
import json
from pathlib import Path
import re
import runpy
from statistics import median


read_capture = runpy.run_path(str(Path(__file__).with_name("clock_trace.py")))["read_capture"]


def rows(path, required=()):
    with path.open() as f:
        reader = csv.DictReader((line for line in f if not line.startswith("#")), delimiter="\t")
        if not reader.fieldnames or not set(required).issubset(reader.fieldnames):
            raise ValueError(f"missing columns in {path.name}")
        data = list(reader)
        if any(None in row or None in row.values() for row in data):
            raise ValueError(f"incomplete or extra fields in {path.name}")
        return data


def table(path, header, data):
    with path.open("w", newline="") as f:
        out = csv.writer(f, delimiter="\t", lineterminator="\n")
        out.writerow(header.split())
        out.writerows(data)


def interpolate(x, x0, y0, x1, y1):
    return y0 + (x - x0) * (y1 - y0) // (x1 - x0)


def cross_windows(root, direct):
    meta = json.loads((root / "windows/meta.json").read_text())
    if meta["wsl_boot_id"] != json.loads((root / "direct/metadata.json").read_text())["boot_id"]:
        raise ValueError("Windows and PTP samples cover different boots")
    raw = [r["raw"] for r in direct]
    pairs = []
    rtts, midpoints, qpc_utc, qpc_raw = [], [], [], []
    for s in rows(root / "windows/samples.tsv"):
        r = {k: int(v) for k, v in s.items()}
        q1, q2 = r["qpc_before_ns"], r["qpc_after_ns"]
        w1, w2 = r["win_before_ns"], r["win_after_ns"]
        x = (r["raw_before_ns"] + r["raw_after_ns"]) // 2
        i = bisect_left(raw, x)
        if i == 0 or i == len(raw) or raw[i]-raw[i-1] > 300_000_000:
            continue
        phc = interpolate(x, raw[i-1], direct[i-1]["phc_ns"], raw[i], direct[i]["phc_ns"])
        rtt = q2 - q1
        low, high = phc - w2, phc - w1
        pairs.append((r["seq"], x, rtt, low, high))
        if rtt <= 2_000_000:
            midpoints.append((low+high)//2)
            rtts.append(rtt)
            qpc_utc.append(((w1-q1) + (w2-q2))//2)
            qpc_raw.append(x-(q1+q2)//2)
    table(root / "windows/phc-comparison.tsv",
          "seq raw_mid_ns qpc_roundtrip_ns interpolated_phc_minus_win_after_ns interpolated_phc_minus_win_before_ns", pairs)
    if not midpoints:
        raise ValueError("No qualifying Windows/PHC overlap")
    return dict(overlap_samples=len(pairs), phc_within_windows_bracket=sum(low <= 0 <= high for _, _, _, low, high in pairs),
                roundtrip_at_most_2ms=len(midpoints),
                median_roundtrip_ns=median(rtts), median_phc_minus_windows_midpoint_ns=median(midpoints),
                largest_absolute_midpoint_ns=max(map(abs, midpoints)),
                windows_utc_minus_qpc_midpoint_span_ns=max(qpc_utc)-min(qpc_utc),
                wsl_raw_minus_qpc_midpoint_span_ns=max(qpc_raw)-min(qpc_raw))


def offset_injections(directory):
    _, _, events = read_capture(directory / "events.txt", "CLOCK_OFFSET")
    profile = directory / "probe-profile.tsv"
    if profile.exists() and any(int(row["misses"]) for row in rows(profile)):
        raise ValueError("missed clock probe events")
    active, injections = {}, []
    failed = 0
    for actor, pid, ns, event, fields in events:
        if event == "inject_offset":
            match = re.fullmatch(r"sec=(-?\d+)\s+nsec=(-?\d+)", fields)
            if not match or pid in active:
                raise ValueError("malformed or duplicate offset injection")
            active[pid] = (actor, ns, int(match[1])*10**9 + int(match[2]))
        elif event == "inject_offset_ret":
            status = re.fullmatch(r"status=(-?\d+)", fields)
            if not status or pid not in active:
                raise ValueError("malformed or unpaired offset injection return")
            task, start, correction = active.pop(pid)
            if task != actor:
                raise ValueError("offset injection task mismatch")
            if int(status[1]) == 0:
                injections.append((pid, actor, start, ns, correction))
            else:
                failed += 1
    if active:
        raise ValueError("offset injection missing a return")
    return injections, failed


def ntp_packets(directory, boot):
    # Ubuntu may use another time service. Only omit this join if no collector
    # was run. A partially written capture must not look like zero matches.
    if not directory.exists():
        return []
    if json.loads((directory / "meta.json").read_text()).get("boot_id") != boot:
        raise ValueError("The NTP and direct clock samples must cover the same boot")
    packets = []
    first = directory / "first-status.txt"
    if first.exists():
        status = first.read_text().splitlines()
        if not status or boot not in status[0]:
            raise ValueError("The cached NTP packet belongs to a different boot")
        msg = json.loads(status[-1])["data"]
        t1, t2, t3, t4 = msg[8:12]
        packets.append((msg[13], ((t2-t1)+(t3-t4))*500, None))
    reports = rows(directory / "packets.tsv", ("packet", "ignored", "offset_us", "read_end_raw_ns"))
    if not reports:
        raise ValueError("incomplete NTP capture with no packet samples")
    for p in reports:
        if p["ignored"] not in ("0", "1"):
            raise ValueError("invalid ignored flag in NTP sample")
        if p["ignored"] == "0":
            packets.append((int(p["packet"]), round(float(p["offset_us"])*1000), int(p["read_end_raw_ns"])))
    return packets


def join_steps(root):
    boot = json.loads((root / "direct/metadata.json").read_text())["boot_id"]
    trace_host = (root / "step-events/host.txt").read_text().splitlines()
    if not boot or "boot_id=" + boot not in trace_host:
        raise ValueError("The kernel and direct clock samples must cover the same boot")
    injections, failed = offset_injections(root / "step-events")
    packets = ntp_packets(root / "ntp", boot)
    jumps = [j for j in rows(root / "direct/events.tsv", ("flags",)) if "wall-minus-monotonic" in j["flags"]]
    out = []
    for pid, actor, start, end, correction in injections:
        candidates = [(p, size) for p, size, read in packets
                      if abs(size-correction) <= 2500 and (read is None or 0 <= read-start < 60*10**9)]
        packet, offset = candidates[0] if len(candidates) == 1 else (None, None)
        match = [j for j in jumps if int(j["before_raw_ns"]) <= start <= end <= int(j["after_raw_ns"])]
        j = match[0] if len(match) == 1 else {}
        out.append((start, end, actor, pid, correction, packet, offset,
                    None if packet is None else offset-correction,
                    j.get("wall_minus_mono_change_ns"), j.get("before_offset_ns"), j.get("after_offset_ns")))
    table(root / "joined-steps.tsv", "raw_start_ns raw_end_ns comm tid injected_ns ntp_packet ntp_offset_ns ntp_minus_injected_ns measured_wall_step_ns wsl_lead_before_ns wsl_lead_after_ns", out)
    summary = {"successful_injections": len(out), "joined_to_ntp": sum(r[5] is not None for r in out),
               "joined_to_ptp_window": sum(r[8] is not None for r in out)}
    if failed:
        summary["failed_injections"] = failed
    if not out:
        print(f"No successful kernel offset injections observed ({failed} failed attempts)")
    return summary


def history(root, old):
    host = (old / "host.txt").read_text()
    journal_file = root / "chrony/historical-journal.tsv"
    with journal_file.open() as journal:
        if journal.readline().strip().removeprefix("# boot_id=") not in host:
            raise ValueError("Original journal and discipline capture have different boot IDs")
    s = rows(old / "samples.tsv")
    raw = [(int(r["raw_before_ns"])+int(r["raw_after_ns"]))//2 for r in s]
    mono = [int(r["mono_ns"]) for r in s]
    detections = {int(r["journal_monotonic_us"]) for r in rows(root / "chrony/historical-resolved.tsv")}
    j = sorted((int(r["journal_monotonic_us"]), int(r["journal_realtime_us"])) for r in rows(journal_file))
    changes = [(a, b) for a, b in zip(j, j[1:])
               if b[0] in detections and abs((b[1]-a[1]) - (b[0]-a[0])) > 50_000]
    out = []
    for sec, fraction in re.findall(r"systemd-timesyn-\d+\s+\[\d+\]\s+\S+\s+(\d+)[.](\d+): apply:", (old / "adjustments.txt").read_text()):
        x = int(sec)*10**9 + int(fraction.ljust(9, "0"))
        i = bisect_left(raw, x)
        if i == 0 or i == len(raw):
            continue
        m = interpolate(x, raw[i-1], mono[i-1], raw[i], mono[i])//1000
        nearby = [(a, b) for a, b in changes if abs(b[0]-m) <= 5000]
        if len(nearby) == 1:
            a, b = nearby[0]
            change = (b[1]-a[1]) - (b[0]-a[0])
            out.append((x, m, *a, *b, change, b[0]-m))
        else:
            out.append((x, m, None, None, None, None, None, None))
    table(root / "historical-join.tsv",
          "systemd_recalc_raw_ns estimated_mono_us before_journal_mono_us before_journal_wall_us after_journal_mono_us after_journal_wall_us net_wall_minus_mono_us endpoint_minus_estimated_mono_us", out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--original", type=Path, help="Original boot's tick discipline directory, for journal join")
    a = p.parse_args()
    direct, _, _ = importlib.import_module("analyze-offset-samples").epoch_samples(a.root / "direct/samples.tsv")
    result = {"windows": cross_windows(a.root, direct), "steps": join_steps(a.root)}
    if a.original:
        history(a.root, a.original)
    (a.root / "join-summary.json").write_text(json.dumps(result, indent=2)+"\n")
