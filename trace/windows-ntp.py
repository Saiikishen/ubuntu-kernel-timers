"""Compare precise Windows UTC against existing public NTP servers, without setting a clock."""
import argparse
import csv
import ctypes
from datetime import datetime, timezone
import ipaddress
import json
from pathlib import Path
import socket
from statistics import median
import struct
import time


NS = 1_000_000_000
NTP_EPOCH = 2_208_988_800
ERA = 1 << 32
SERVERS = {"ntp.ubuntu.com": 3, "time.cloudflare.com": 1, "time.google.com": 1}
FIELDS = """round server address status t1_utc_ns t2_server_ns t3_server_ns t4_utc_ns
qpc_before_ns qpc_after_ns li stratum version mode root_delay_ns root_dispersion_ns
delay_ns lower_ns offset_ns upper_ns response_hex""".split()


def utc_reader():
    getter = ctypes.WinDLL("kernel32").GetSystemTimePreciseAsFileTime
    getter.argtypes = [ctypes.POINTER(ctypes.c_uint64)]
    getter.restype = None
    stamp = ctypes.c_uint64()

    def now():
        getter(ctypes.byref(stamp))
        return (stamp.value - 116444736000000000) * 100

    return now


def encode(ns):
    sec, frac = divmod(ns, NS)
    return struct.pack("!II", (sec + NTP_EPOCH) % ERA, frac * ERA // NS)


def decode(data, near_ns):
    sec, frac = struct.unpack("!II", data)
    # Unfold the NTP era nearest to the client's known calendar year.
    sec += ((near_ns // NS + NTP_EPOCH - sec + ERA // 2) // ERA) * ERA
    return (sec - NTP_EPOCH) * NS + frac * NS // ERA


def probe(ip, now, timeout):
    row = {}
    try:
        family = socket.AF_INET6 if ipaddress.ip_address(ip).version == 6 else socket.AF_INET
        with socket.socket(family, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            sock.connect((ip, 123))
            msg = bytearray(48)
            msg[0] = (4 << 3) | 3
            q1 = time.perf_counter_ns()
            t1 = now()
            row.update(qpc_before_ns=q1, t1_utc_ns=t1)
            msg[40:] = encode(t1)
            sock.send(msg)
            packet = sock.recv(1024)
            t4 = now()
            q4 = time.perf_counter_ns()
            row.update(t4_utc_ns=t4, qpc_after_ns=q4, response_hex=packet.hex())
        if len(packet) < 48:
            raise ValueError("short reply")
        li, ver, mode = packet[0] >> 6, (packet[0] >> 3) & 7, packet[0] & 7
        row.update(li=li, version=ver, mode=mode, stratum=packet[1])
        if packet[24:32] != msg[40:] or mode != 4 or ver not in (3, 4):
            raise ValueError("unmatched reply")
        if packet[1] == 0:
            raise ValueError("KoD-" + repr(packet[12:16]))
        if not 1 <= packet[1] <= 15 or li == 3 or bytes(8) in (packet[32:40], packet[40:48]):
            raise ValueError("unsynchronised or missing timestamps")
        t2, t3 = decode(packet[32:40], t1), decode(packet[40:48], t1)
        delay = t4 - t1 - (t3 - t2)
        low, high = t3 - t4, t2 - t1
        rd, disp = struct.unpack("!iI", packet[4:12])
        row.update(t2_server_ns=t2, t3_server_ns=t3, root_delay_ns=round(rd*NS/65536),
                   root_dispersion_ns=round(disp*NS/65536), delay_ns=delay, lower_ns=low,
                   offset_ns=(low+high)//2, upper_ns=high)
        if t3 < t2 or delay < 0 or abs((t4-t1)-(q4-q1)) > 2_000_000:
            raise ValueError("nonmonotonic timestamps or UTC/QPC disagreement")
        if delay > NS:
            raise ValueError("round trip above 1 s")
        row["status"] = "ok"
    except (OSError, ValueError) as exc:
        row["status"] = str(exc)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rounds", type=int, default=5, choices=range(1, 16), metavar="1..15")
    parser.add_argument("--interval", type=int, default=20, help="minimum seconds between probe rounds")
    parser.add_argument("--pool", action="store_true", help="query an IPv4 address from each of the four numbered NTP Pool names")
    parser.add_argument("--previous-ip", type=ipaddress.ip_address, help="also query the exact address of an earlier NTP peer")
    args = parser.parse_args()
    if args.interval < 16:
        parser.error("use an interval of at least 16 s")
    now = utc_reader()
    args.output.mkdir(parents=True, exist_ok=False)
    dns, targets = {}, []
    servers = {f"{i}.pool.ntp.org": 1 for i in range(4)} if args.pool else SERVERS
    if args.previous_ip:
        targets.append(("previous-peer", str(args.previous_ip)))
    for host, maximum in servers.items():
        try:
            ips = sorted({s[4][0] for s in socket.getaddrinfo(host, 123, socket.AF_INET, socket.SOCK_DGRAM)})
        except OSError as exc:
            dns[host] = str(exc)
            continue
        dns[host] = ips
        already_selected = {ip for _, ip in targets}
        targets.extend((host, ip) for ip in [ip for ip in ips if ip not in already_selected][:maximum])
    metadata = {"start_displayed_utc": datetime.now(timezone.utc).isoformat(), "ipv4_dns": dns,
                "qpc": time.get_clock_info("perf_counter").implementation,
                "windows_utc": "GetSystemTimePreciseAsFileTime", "rounds": args.rounds,
                "interval_s": args.interval, "timeout_s": 2, "targets": targets}
    (args.output / "meta.json").write_text(json.dumps(metadata, indent=2)+"\n")
    blocked, accepted = set(), []
    with (args.output / "packets.tsv").open("x", newline="", buffering=1) as f:
        writer = csv.DictWriter(f, FIELDS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for n in range(args.rounds):
            start = time.monotonic()
            for host, ip in targets:
                if ip in blocked:
                    continue
                row = dict(probe(ip, now, 2), server=host, address=ip, round=n+1)
                writer.writerow(row)
                if str(row["status"]).startswith("KoD-"):
                    blocked.add(ip)
                if row["status"] == "ok":
                    accepted.append(row)
            if n+1 < args.rounds and targets and len(blocked) < len(targets):
                time.sleep(max(0, start + args.interval - time.monotonic()))
    result = {}
    for host in dict.fromkeys([*servers, *(host for host, _ in targets)]):
        values = [r for r in accepted if r["server"] == host]
        if values:
            best = min(values, key=lambda r: r["delay_ns"])
            result[host] = {"accepted": len(values), "median_offset_ns": median(r["offset_ns"] for r in values),
                            "lowest_delay_row": {k: best[k] for k in ("round","address","delay_ns","lower_ns","offset_ns","upper_ns")}}
    print(json.dumps(result, indent=2))
    (args.output / "summary.json").write_text(json.dumps(result, indent=2)+"\n")
    if any(host not in result for host in servers) or (args.previous_ip and "previous-peer" not in result):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
