"""Plot the recorded day and bound linear offset changes allowed by NTP transit times."""
import argparse
import csv
from datetime import date, datetime, timezone
from itertools import product
import json
from pathlib import Path
import re
from statistics import median


def rows(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def read_packets(directory):
    packets = []
    for row in rows(directory / "packets.tsv"):
        if row["status"] == "ok":
            packet = {k: (int(v) if k.endswith("_ns") else v) for k, v in row.items()}
            packet["refid"] = bytes.fromhex(row["response_hex"])[12:16].hex()
            packets.append(packet)
    return packets


def rate_bounds(packets, include_root):
    # For affine offset b + r*t, nonnegative travel implies
    # b + r*T1 <= T2-T1 and b + r*T4 >= T3-T4. Eliminate b pairwise.
    # Different packets to one endpoint may have completely different path asymmetry.
    lower, upper = float("-inf"), float("inf")
    for i, j in product(packets, repeat=2):
        dt = i["t4_utc_ns"] - j["t1_utc_ns"]
        diff = i["lower_ns"] - j["upper_ns"]
        if include_root:
            for p in (i, j):
                diff -= p["root_dispersion_ns"] + max(0, p["root_delay_ns"]) / 2
        if dt > 0:
            lower = max(lower, 1e6 * diff / dt)
        elif dt < 0:
            upper = min(upper, 1e6 * diff / dt)
        elif diff > 0:
            raise ValueError("inconsistent simultaneous bounds")
    return lower, upper


def windows_stamp(value):
    return datetime.fromisoformat(re.sub(r"([.]\d{6})\d+", r"\1", value).replace("Z", "+00:00"))


def clock_cycles(root, context):
    # Compare adjacent pool selections to the clock sets within five seconds.
    # Record power history within the *open* interval between those selections.
    sets = rows(root / "events/kernel-clock-sets.tsv")
    applications = [(windows_stamp(s["UTC"]), int(s["Delta100ns"])) for s in sets
                    if s["Reason"] == "1" and s["Process"].lower() == "svchost.exe"]
    hardware = [windows_stamp(s["UTC"]) for s in sets if s["Reason"] == "2"]
    boots = list(map(windows_stamp, context["retained_kernel_starts_utc"]))
    selected = sorted((windows_stamp(s["UTC"]), s["Source"])
                      for s in rows(root / "events/pool-reachability.tsv")
                      if s["Id"] == "35" and s["Source"].endswith(".pool.ntp.org"))
    with (root / "sync-cycles.tsv").open("w", newline="") as f:
        out = csv.writer(f, delimiter="\t", lineterminator="\n")
        out.writerow("prior_selection_utc selection_utc server matching_set_count net_clock_change_100ns rtc_sets_since_prior os_starts_since_prior".split())
        for (previous, _), (end, server) in zip(selected, selected[1:]):
            if (end-previous).total_seconds() <= 10:
                raise ValueError("overlapping clock-set matching windows")
            nearby = [change for t, change in applications if abs((end-t).total_seconds()) <= 5]
            out.writerow((previous.isoformat(), end.isoformat(), server, len(nearby),
                          sum(nearby) if nearby else "", sum(previous < t < end for t in hardware),
                          sum(previous < t < end for t in boots)))


def analyze(root, first, second):
    stats = []
    changes = []
    for addr in sorted({r["address"] for r in first} & {r["address"] for r in second}):
        a = [r for r in first if r["address"] == addr]
        b = [r for r in second if r["address"] == addr]
        if len(a) == 0 or len(b) == 0:
            continue
        transport = rate_bounds(a+b, False)
        expanded = rate_bounds(a+b, True)
        stats.append((a[0]["server"], addr, len(a), len(b), median(r["offset_ns"] for r in a),
                      median(r["offset_ns"] for r in b), *transport, *expanded))
        # This lower limit on the increase between two instants needs no linear-rate assumption.
        common_refs = sorted({p["refid"] for p in a} & {p["refid"] for p in b})
        for ref in [None, *common_refs]:
            early = [p for p in a if ref is None or p["refid"] == ref]
            late = [p for p in b if ref is None or p["refid"] == ref]
            left = min(early, key=lambda p: p["upper_ns"])
            right = max(late, key=lambda p: p["lower_ns"])
            if left["t4_utc_ns"] >= right["t1_utc_ns"]:
                raise ValueError("First and later capture groups must be disjoint and chronological")
            changes.append((left["server"], addr, ref or "any", left["refid"], right["refid"],
                            left["t1_utc_ns"], right["t4_utc_ns"], left["upper_ns"],
                            right["lower_ns"], right["lower_ns"]-left["upper_ns"],
                            max(p["lower_ns"] for p in early+late), min(p["upper_ns"] for p in early+late)))
    if not stats:
        raise ValueError("no successful common endpoint")
    with (root / "rate-bounds.tsv").open("w", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow("server address first_n later_n first_median_ns later_median_ns transit_min_ppm transit_max_ppm root_expanded_min_ppm root_expanded_max_ppm".split())
        writer.writerows(stats)
    with (root / "growth-bounds.tsv").open("w", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow("server address ref_filter earlier_refid later_refid earlier_t1_ns later_t4_ns earlier_offset_upper_ns later_offset_lower_ns guaranteed_increase_lower_ns constant_offset_min_ns constant_offset_max_ns".split())
        writer.writerows(changes)


def plot(root, day, first, later):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as dates
    import matplotlib.pyplot as plt

    def utc(ns):
        return datetime.fromtimestamp(ns / 1e9, timezone.utc)

    local = [(datetime.fromisoformat(r["estimated_ntp_utc"]), int(r["network_minus_wsl_us"])/1e6)
             for r in rows(root / "history-wsl/first-sync.tsv") if r["estimated_ntp_utc"].startswith(day.isoformat())]
    archive = rows(root / "history-wsl/archived-brackets.tsv")
    fig, (top, detail) = plt.subplots(2, 1, figsize=(9.3, 6.0), layout="constrained",
                                     gridspec_kw={"height_ratios": [1.65, 1]})
    top.scatter([t for t, _ in local], [o for _, o in local], marker="o", color="#a74c19", s=36,
                label="WSL startup estimate", zorder=3)
    for i, r in enumerate(archive):
        top.plot([datetime.fromisoformat(r["server_receive_utc"])]*2,
                 [int(r["network_minus_windows_lower_ns"])/1e9, int(r["network_minus_windows_upper_ns"])/1e9],
                 color="#176981", lw=2, label="Windows / Ubuntu packet bounds" if i == 0 else None)
    # Draw only events recovered from the actual machine.
    context = json.loads((root / "windows-context.json").read_text(encoding="utf-8-sig"))
    stop = windows_stamp(context["tick_crosscheck"]["last_time_service_stop_utc"])
    wakes = [windows_stamp(w["wake_utc"]) for w in context["power_troubleshooter"]]
    for t, name in [(stop, "Windows Time stopped"), (max(wakes), "Resumed")]:
        if t.date() == day:
            top.axvline(t, lw=.8, ls="--", color="#677682")
            top.text(t, .12, name, rotation=90, va="bottom", ha="right", fontsize=8, color="#43515b")
    top.legend(loc="upper left", fontsize=9, frameon=False)
    top.set_ylim(0, max([o for _, o in local]+[3])+.15)
    top.set_title("When did the clock gap appear?", loc="left", fontweight="bold", fontsize=16)
    top.set_ylabel("Network time ahead (s)")
    for server, color, name in [("time.google.com","#94581d","Google"),("ntp.ubuntu.com","#176981","Ubuntu"),("time.cloudflare.com","#62457b","Cloudflare")]:
        r = [p for p in first+later if p["server"] == server]
        t = [utc(p["t1_utc_ns"]) for p in r]
        m = [p["offset_ns"]/1e9 for p in r]
        detail.vlines(t, [p["lower_ns"]/1e9 for p in r], [p["upper_ns"]/1e9 for p in r], color=color, alpha=.25, lw=1.1)
        detail.scatter(t, m, s=12, label=name, color=color, zorder=2)
    detail.set_title("Direct Windows measurements • dots show NTP estimates, bars allow unequal transit times", fontsize=10, loc="left")
    detail.legend(loc="upper left", frameon=False, ncols=3, fontsize=8)
    detail.set_ylabel("Network time ahead (s)")
    for axis in (top, detail):
        axis.xaxis.set_major_formatter(dates.DateFormatter("%H:%M", tz=timezone.utc))
        axis.set_xlabel(f"UTC on {day.isoformat()}")
        axis.spines[["top","right"]].set_visible(False)
        axis.grid(axis="y", alpha=.18)
    fig.savefig(root / "offset-history.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--plot-date", type=date.fromisoformat)
    arg = parser.parse_args()
    first = read_packets(arg.root / "network")
    later = read_packets(arg.root / "network/later")
    extended = arg.root / "network/extended/packets.tsv"
    if extended.is_file():
        later.extend(read_packets(extended.parent))
    analyze(arg.root, first, later)
    clock_cycles(arg.root, json.loads((arg.root / "windows-context.json").read_text(encoding="utf-8-sig")))
    if arg.plot_date:
        plot(arg.root, arg.plot_date, first, later)
