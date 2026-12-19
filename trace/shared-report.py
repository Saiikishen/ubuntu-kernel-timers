"""Compare the host-observed signal handler store to guest ftrace and external timestamps."""

import argparse
import csv
from pathlib import Path
import re
from statistics import median

from analyze import BOUND, CLOCKS, SECOND, load, ms, require, tsv


def classification(low, high):
    if low >= BOUND:
        return "late"
    if high < BOUND:
        return "within"
    return "unresolved"


def transitions(rows, count):
    expected = [("R", 0), ("A", 0), ("B", 0)] + [("W", i) for i in range(1, count + 1)]
    require([(r["marker"], int(r["index"])) for r in rows] == expected,
            "missing, repeated or out-of-order shared-memory transition")
    bounds = [(int(r["last_negative_before_ns"]), int(r["first_positive_after_ns"])) for r in rows]
    require(all(0 < low <= high for low, high in bounds), "invalid sampling interval")
    require(all(a <= b and c <= d for (a, c), (b, d) in zip(bounds, bounds[1:])),
            "shared-memory transition bounds go backwards")
    return dict(zip(expected, bounds))


def calibration_rate(guest, raw, windows):
    # Each P is bracketed on both clocks. Pair corresponding pre- and post-run
    # markers; these overlapping intervals are descriptive, not replications.
    pings = [r for r in raw if r["marker"] == "P"]
    win_pings = [r for r in windows if r["marker"] == "P"]
    pres = [r for r in guest if r["kind"] == "ping-pre"]
    posts = [r for r in guest if r["kind"] == "ping-post"]
    require(len(pres) == len(posts) == 16 and len(pings) == len(win_pings) == 32,
            "pre/post ping calibration incomplete")
    rates = []
    win_rates = []
    for g0, g1, h0, h1, w0, w1 in zip(pres, posts, pings[:16], pings[16:],
                                         win_pings[:16], win_pings[16:]):
        g_low = int(g1["before_ns"]) - int(g0["after_ns"])
        g_high = int(g1["after_ns"]) - int(g0["before_ns"])
        h_low = int(h1["before_ns"]) - int(h0["after_ns"])
        h_high = int(h1["after_ns"]) - int(h0["before_ns"])
        require(0 < g_low <= g_high and 0 < h_low <= h_high, "invalid paired clock calibration")
        rates.append((1000 * g_low / h_high, 1000 * g_high / h_low))
        if w0["queue_lower_ns"] and w1["queue_lower_ns"]:
            w_low = int(w1["queue_lower_ns"]) - int(w0["host_recv_ns"])
            w_high = int(w1["host_recv_ns"]) - int(w0["queue_lower_ns"])
            require(0 < w_low <= w_high, "invalid Windows marker receipt interval")
            win_rates.append((1000 * w_low / h_high, 1000 * w_high / h_low))
    def envelope(pairs):
        return (f"[{min(low for low, _ in pairs):.3f}, {max(high for _, high in pairs):.3f}]"
                if pairs else "unavailable")
    return envelope(rates), envelope(win_rates), len(win_rates)


def measure(path, trial):
    guest = tsv(path / "probe.tsv")
    require(all(row.get("shared_page") == "1" for row in guest),
            f"{path}: guest did not use shared-memory witness")
    source_values = None
    if trial.upstream is not None:
        start = trial.upstream["upstream_start_ns"]
        source_values = [int(r["before_ns"]) - start - int(r["index"]) * SECOND
                         for r in guest if r["kind"] == "wake"]
        require(len(source_values) == 5 == trial.upstream["signal_count"],
                "expected five upstream periodic signals")
        maximum = max(0, *source_values)
        early = int(any(v < 0 for v in source_values))
        require(maximum == trial.upstream["original_max_ns"] and
                early == trial.upstream["timer_fired_early"], "upstream original computation differs")
        stdout = (path / "upstream-output.txt").read_text()
        for label, value, ok in (("max latency", maximum, maximum < BOUND),
                                 ("timer fired early", early, not early)):
            pattern = (r"^CLOCK_MONOTONIC\s+RELTIME PERIODIC " + label +
                       r":\s+(\d+)(?: ns)?\s+:\s+\[(OK|FAILED)\]\s*$")
            require(re.findall(pattern, stdout, flags=re.MULTILINE) ==
                    [(str(value), "OK" if ok else "FAILED")],
                    f"upstream printed {label} check differs from captured signal timestamps")
    shared = transitions(tsv(path / "shared.tsv"), len(trial.wakes))
    raw = {r["marker"]: r for r in tsv(path / "qemu-raw.tsv") if r["marker"] in ("A", "B")}
    # timer_settime follows the A port write and pre-arm store, and precedes
    # the post-arm store and B port write. Any of those actions may happen
    # while the host poller is asleep; intersect the valid bounds.
    arm_low = max(int(raw["A"]["before_ns"]), shared["A", 0][0])
    arm_high = min(int(raw["B"]["after_ns"]), shared["B", 0][1])
    require(arm_low <= arm_high, f"{path}: independent arming intervals are disjoint")
    results = []
    for wake in trial.wakes:
        i = wake["index"]
        lower, upper = shared["W", i]
        require(upper >= arm_low, f"{path}: wake before timer arm")
        low = lower - arm_high - i * SECOND
        high = upper - arm_low - i * SECOND
        guest = wake["guest_handler_late_ns"]
        result = {
            **wake,
            "host_arm_bound_width_ns": arm_high - arm_low,
            "host_store_sample_width_ns": upper - lower,
            "host_store_late_low_ns": low, "host_store_late_high_ns": high,
            "host_store_class": classification(low, high),
            "guest_handler_class": classification(guest, guest),
            "guest_minus_store_low_ns": guest - high, "guest_minus_store_high_ns": guest - low,
        }
        if source_values is not None:
            result.update(upstream_original_latency_ns=source_values[i - 1],
                          upstream_original_max_ns=maximum, upstream_original_early=early,
                          upstream_case_verdict="PASS" if maximum < BOUND and not early else "FAIL")
        results.append(result)
    return results


def bounds_text(rows, key, aggregate):
    low = aggregate(r[f"{key}_low_ns"] for r in rows)
    high = aggregate(r[f"{key}_high_ns"] for r in rows)
    return f"[{ms(low)}, {ms(high)}]"


def report(groups):
    lines = [
        "# Shared-memory handler-entry observations", "",
        "Each signal handler publishes its ordinal in an aligned shared-memory word before "
        "reading the guest clock or writing the I/O-port marker. WSL timestamps the last poll "
        "that saw the old ordinal and the first poll that saw the new one using "
        "CLOCK_MONOTONIC_RAW. The deadline for sample n is the host arming interval plus n seconds. "
        "The guest and host clock origins need no synchronization.", "",
        "The table gives bounds in milliseconds. Each median and maximum uses both ends of the "
        "per-wake uncertainty intervals. A host store is classified late when its entire interval "
        "is at least 40 ms, within when its entire interval is below 40 ms, and unresolved otherwise.",
        "",
        "| Clock | Boot | Wakes | Host median | Host maximum | Host late / within / unresolved | "
        "Guest late | Both late | Guest late, host within | Host late, guest within |",
        "|---|---:|---:|---|---|---|---:|---:|---:|---:|",
    ]
    for (clock, rep), rows in groups.items():
        host = [r["host_store_class"] for r in rows]
        guest = [r["guest_handler_class"] for r in rows]
        pairs = list(zip(guest, host))
        lines.append(f"| {clock} | {rep} | {len(rows)} | {bounds_text(rows,'host_store_late',median)} "
                     f"| {bounds_text(rows,'host_store_late',max)} | "
                     f"{host.count('late')} / {host.count('within')} / {host.count('unresolved')} | "
                     f"{guest.count('late')} | {pairs.count(('late','late'))} | "
                     f"{pairs.count(('late','within'))} | {pairs.count(('within','late'))} |")
    upstream_groups = [(pair, rows) for pair, rows in groups.items() if "upstream_case_verdict" in rows[0]]
    if upstream_groups:
        require(len(upstream_groups) == len(groups), "mixed upstream and stand-alone probes")
        lines.extend(["", "## Instrumented upstream case", "",
                      "The unpinned upstream CLOCK_MONOTONIC relative periodic scenario reports five "
                      "signals. Its original start timestamp and handler reads reproduce the source "
                      "maximum and early-fire verdict printed by this case. The upstream verdict "
                      "applies to the selected case only.", "",
                      "| Clock | Boot | Upstream maximum, ms | Fired early | Upstream case verdict |",
                      "|---|---:|---:|---|---|"])
        for (clock, rep), rows in upstream_groups:
            row = rows[0]
            lines.append(f"| {clock} | {rep} | {ms(row['upstream_original_max_ns'])} | "
                         f"{'yes' if row['upstream_original_early'] else 'no'} | "
                         f"{row['upstream_case_verdict']} |")
    lines.extend(["", "## Stage timing and observer resolution", "",
                  "Each stage is in guest monotonic milliseconds (median / maximum). The expiry event "
                  "records the kernel invoking the timer callback. The wakeup event marks the task "
                  "runnable; the scheduler switch selects the task to run. A partial count marks "
                  "samples with an unambiguous stage join.", "",
                  "| Clock | Deadline to expiry | Expiry to waking | Waking to runnable | "
                  "Runnable to switch | Switch to handler read | Max host store polling interval | "
                  "Max arming uncertainty |",
                  "|---|---|---|---|---|---|---:|---:|"])
    for clock in CLOCKS:
        rows = [r for (c, _), trial in groups.items() if c == clock for r in trial]
        values = []
        for stage in ("guest_deadline_to_expire_ns", "guest_expire_to_waking_ns",
                      "guest_waking_to_runnable_ns", "guest_runnable_to_switch_ns",
                      "guest_switch_to_app_ns"):
            observed = [r[stage] for r in rows if isinstance(r[stage], int)]
            if observed:
                text = f"{ms(median(observed))} / {ms(max(observed))}"
                if len(observed) < len(rows):
                    text += f" ({len(observed)}/{len(rows)})"
                values.append(text)
            else:
                values.append("unavailable")
        values += [ms(max(r["host_store_sample_width_ns"] for r in rows)),
                   ms(max(r["host_arm_bound_width_ns"] for r in rows))]
        lines.append("| " + " | ".join([clock, *values]) + " |")
    lines.extend(["", "The store is an early observable point in userspace. It follows signal "
                  "delivery and the handler's entry instructions. Store visibility and polling "
                  "are observed on the same physical host as WSL and the guest. The Windows QPC "
                  "socket receipt and QEMU write are later events on the port-marker path. A wide "
                  "polling interval limits what can be inferred about the corresponding wake. "
                  "The per-wake TSV includes both independent marker estimates and the difference "
                  "between the guest read and the shared-store lateness bounds."])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--per-wake", type=Path)
    args = parser.parse_args()
    try:
        require(args.repetitions > 0, "repetitions must be positive")
        trials = load(args.root, args.repetitions)
        groups = {}
        for t in trials:
            groups[t.clock, t.rep] = measure(args.root / t.clock / f"rep{t.rep}", t)
        if args.per_wake:
            with args.per_wake.open("w", encoding="utf-8", newline="") as out:
                writer = csv.DictWriter(out, next(iter(groups.values()))[0].keys(),
                                        delimiter="\t", lineterminator="\n")
                writer.writeheader()
                for rows in groups.values():
                    writer.writerows(rows)
        print(report(groups))
        print("\n## Guest clock progress between calibration markers\n")
        print("For each of 16 marker pairs spanning the run, guest MONOTONIC and WSL RAW bracket "
              "the same synchronous I/O operation at both ends. The envelope covers all paired "
              "bounds. At matched elapsed rates one WSL RAW second corresponds to 1,000 guest ms. "
              "These intervals overlap. They do not estimate the rate at a particular expiry.\n")
        print("Windows QPC times receipt of the same bytes. Its envelope includes local queue "
              "arrival uncertainty. Unequal transport delays at the two ends can also change "
              "that ratio. The Windows column is an external consistency check.\n")
        print("| Clock | Boot | Guest elapsed ms per WSL RAW second | "
              "Windows local-arrival ms per WSL RAW second | Windows pairs |")
        print("|---|---:|---|---|---:|")
        for clock, rep in groups:
            directory = args.root / clock / f"rep{rep}"
            guest, windows, count = calibration_rate(tsv(directory / "probe.tsv"),
                                                     tsv(directory / "qemu-raw.tsv"),
                                                     tsv(directory / "host-clock.tsv"))
            print(f"| {clock} | {rep} | {guest} | {windows} | {count}/16 |")
    except (OSError, ValueError, KeyError, IndexError) as error:
        parser.exit(1, f"shared-memory comparison failed: {error}\n")


if __name__ == "__main__":
    main()
