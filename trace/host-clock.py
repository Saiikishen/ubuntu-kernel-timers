"""Timestamp timer-probe bytes outside the guest using Windows QPC or Linux RAW."""

import argparse
from collections import Counter
import csv
import json
import platform
import re
import select
import socket
import sys
import time
from pathlib import Path


FIELDS = ("index", "marker", "batch", "batch_bytes", "queue_lower_ns", "host_recv_ns")


def reference_clock():
    if sys.platform == "win32":
        info = time.get_clock_info("perf_counter")
        if "QueryPerformanceCounter" not in info.implementation:
            raise RuntimeError(f"unexpected Windows clock: {info.implementation}")
        return time.perf_counter_ns, info.implementation, info.resolution
    if hasattr(time, "CLOCK_MONOTONIC_RAW"):
        which = time.CLOCK_MONOTONIC_RAW
        return lambda: time.clock_gettime_ns(which), "CLOCK_MONOTONIC_RAW", time.clock_getres(which)
    raise RuntimeError("this collector requires Windows QPC or Linux CLOCK_MONOTONIC_RAW")


def address(value):
    try:
        host, port = value.rsplit(":", 1)
        port = int(port)
        if not host or not 1 <= port <= 65535:
            raise ValueError
        return host, port
    except ValueError:
        raise argparse.ArgumentTypeError("expected HOST:PORT with a valid port") from None


def connect(peer, deadline):
    last_error = None
    while time.monotonic() < deadline:
        try:
            return socket.create_connection(peer, timeout=0.5)
        except OSError as error:
            last_error = error
            time.sleep(0.05)
    raise TimeoutError(f"no connection to {peer}: {last_error}")


def capture(sock, now, deadline, rows, connection):
    # A failed nonblocking read observes an empty local socket queue at some
    # point during that call. Its START supplies a conservative lower bound for
    # the next local queue arrival. The successful read supplies the upper bound.
    # Neither bounds guest-to-collector propagation or Windows forwarding delay.
    sock.setblocking(False)
    last_empty = None
    batch = 0
    while time.monotonic() < deadline:
        before = now()
        try:
            data = sock.recv(4096)
        except BlockingIOError:
            last_empty = before
            select.select([sock], [], [], 0.002)
            continue
        after = now()
        if not data:
            if not rows:
                return False  # A localhost forwarder can briefly accept before QEMU is ready.
            raise ValueError("connection closed before the final D marker")
        if not rows:
            connection["first_batch_delay_ns"] = after - connection["connected_ns"]
        batch += 1
        for value in data:
            marker = chr(value) if 32 <= value < 127 else f"0x{value:02x}"
            rows.append((len(rows) + 1, marker, batch, len(data), last_empty, after))
        if b"D" in data:
            return True
    raise TimeoutError("capture timed out waiting for the final D marker")


def summarize(rows, samples, pings):
    markers = "".join(row[1] for row in rows)
    expected = "P" * pings + "AB" + "W" * samples + "P" * pings + "D"
    ambiguous = [i for i, m, _, count, lo, _ in rows
                 if m in {"A", "B", "W"} and (count != 1 or lo is None)]
    widths = [hi - lo for _, m, _, _, lo, hi in rows if m in {"A", "B", "W"} and lo is not None]
    calibration = []
    if markers == expected:
        for first in (0, pings + 2 + samples):
            burst = rows[first:first + pings]
            intervals = [b[5] - a[5] for a, b in zip(burst, burst[1:])]
            calibration.append({
                "observed_interarrival_min_ns": min(intervals),
                "observed_interarrival_max_ns": max(intervals),
                "batched_ping_count": sum(row[3] > 1 for row in burst),
            })
    return {
        "protocol_ok": markers == expected,
        "ordering": markers,
        "counts": dict(Counter(row[1] for row in rows)),
        "expected_wake_markers": samples,
        "ambiguous_arm_or_wake_indices": ambiguous,
        "max_arm_or_wake_local_queue_window_ns": max(widths, default=None),
        "ping_bursts": calibration,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--connect", type=address, metavar="HOST:PORT")
    mode.add_argument("--listen", type=address, metavar="HOST:PORT")
    parser.add_argument("--samples", default=15, type=int)
    parser.add_argument("--pings", default=16, type=int)
    parser.add_argument("--timeout", default=180.0, type=float)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--ready-file", type=Path)
    parser.add_argument("--nsleep", action="store_true", help="expect one start/end pair per nanosleep")
    parser.add_argument("--strict-batches", action="store_true",
                        help="fail on grouped or unbracketed arm/wake observations")
    args = parser.parse_args()
    if args.samples < 1 or args.pings < 2 or args.timeout <= 0:
        parser.error("need positive samples and timeout and at least two pings per burst")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    metadata = args.output.with_suffix(".json")
    if metadata.exists() or metadata == args.output:
        parser.error(f"metadata path exists or conflicts: {metadata}")
    now, clock, resolution = reference_clock()
    rows = []
    peer = args.connect or args.listen
    listener = None
    deadline = time.monotonic() + args.timeout
    error = None
    launched = now()
    empty_connections = 0
    connection = {}
    with args.output.open("x", newline="", encoding="ascii") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(FIELDS)
        try:
            if args.listen:
                listener = socket.create_server(peer)
            if args.ready_file:
                with args.ready_file.open("x", encoding="ascii") as ready:
                    ready.write(f"{peer[0]}:{peer[1]}\n")
            print(f"Ready: {clock} {'connect' if args.connect else 'listen'} {peer}", flush=True)
            while time.monotonic() < deadline:
                if listener:
                    listener.settimeout(max(0.001, deadline - time.monotonic()))
                    sock = listener.accept()[0]
                else:
                    sock = connect(peer, deadline)
                with sock:
                    connection = {"connected_ns": now()}
                    if capture(sock, now, deadline, rows, connection):
                        break
                empty_connections += 1
                time.sleep(0.05)
        except (OSError, ValueError) as exc:
            error = str(exc)
        finally:
            if listener:
                listener.close()
            writer.writerows(rows)
    if args.nsleep:
        sequence = "".join(row[1] for row in rows)
        report = {"protocol_ok": bool(re.fullmatch(r"P(?:SE)+D", sequence)),
                  "ordering": sequence, "counts": dict(Counter(sequence)),
                  "ambiguous_arm_or_wake_indices": []}
    else:
        report = summarize(rows, args.samples, args.pings)
    if not report["protocol_ok"]:
        error = error or "incomplete or out-of-order marker protocol"
        leading = len(report["ordering"]) - len(report["ordering"].lstrip("P"))
        remaining = "AB" + "W" * args.samples + "P" * args.pings + "D"
        if not args.nsleep and leading < args.pings and report["ordering"][leading:] == remaining:
            error += (f": received {leading} of {args.pings} leading calibration bytes. "
                      "Check QEMU port.bin for the source-side sequence. Retain and repeat the trial.")
    if args.strict_batches and report["ambiguous_arm_or_wake_indices"]:
        error = error or "grouped or unbracketed arm/wake markers"
    report.update(platform=platform.system(), clock=clock, resolution_seconds=resolution,
                  collector_started_ns=launched, connection=connection,
                  connections_closed_before_any_data=empty_connections,
                  endpoint=list(peer), mode="connect" if args.connect else "listen", error=error)
    with metadata.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    if error:
        parser.exit(1, error + "\n")
    print(f"Captured {len(rows)} marker bytes on {clock}", flush=True)


if __name__ == "__main__":
    main()
