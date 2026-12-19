"""Compare upstream nsleep-lat's original verdicts with external time for the same sleeps."""

import argparse
from bisect import bisect_left, bisect_right
from collections import defaultdict
import csv
from pathlib import Path
import re
from statistics import median

from analyze import BOUND, field, ms, require, tsv


CLOCK_NAMES = {0: "CLOCK_REALTIME", 1: "CLOCK_MONOTONIC", 4: "CLOCK_MONOTONIC_RAW",
               5: "CLOCK_REALTIME_COARSE", 6: "CLOCK_MONOTONIC_COARSE", 7: "CLOCK_BOOTTIME",
               8: "CLOCK_REALTIME_ALARM", 9: "CLOCK_BOOTTIME_ALARM", 11: "CLOCK_TAI"}
LENGTHS = (10, 1000, 100000, 10000000, 1000000000)


def cdiv(total, count):
    """Match C integer division for signed lateness values."""
    return total // count if total >= 0 else -((-total) // count)


class HostClocks:
    def __init__(self, directory):
        rows = tsv(directory / "host-clock-pairs.tsv")
        self.low = [int(r["raw_before_ns"]) for r in rows]
        self.high = [int(r["raw_after_ns"]) for r in rows]
        self.middle = [(a + b) // 2 for a, b in zip(self.low, self.high)]
        self.mono = [int(r["mono_ns"]) for r in rows]
        self.tick = [(int(r["timex_raw_after_ns"]), int(r["tick_us"]), int(r["freq_scaled_ppm"]))
                     for r in rows if r.get("tick_us")]
        self.tick_times = [r[0] for r in self.tick]
        require(len(rows) >= 2 and all(a <= b for a, b in zip(self.low, self.high)) and
                all(a < b for a, b in zip(self.high, self.low[1:])) and
                all(a < b for a, b in zip(self.mono, self.mono[1:])), "invalid host clock samples")

    @staticmethod
    def linear(t, x, y):
        right = bisect_right(x, t)
        require(0 < right < len(x), "requested timestamp outside clock sample coverage")
        a = right - 1
        return y[a] + (t-x[a]) * (y[right]-y[a]) // (x[right]-x[a])

    def interpolate(self, raw_ns):
        return self.linear(raw_ns, self.middle, self.mono)

    def sampled_ticks(self, start, end):
        first, stop = bisect_left(self.tick_times, start), bisect_right(self.tick_times, end)
        values = [r[1] for r in self.tick[first:stop]]
        return len(values), ",".join(str(t) for t in sorted(set(values)))

    def surrounding_tick(self, start, end):
        left = bisect_left(self.tick_times, start) - 1
        right = bisect_right(self.tick_times, end)
        if left < 0 or right >= len(self.tick) or right-left < 3:
            return "insufficient samples"
        values = {r[1] for r in self.tick[left:right+1]}
        return str(values.pop()) if len(values) == 1 else "mixed"

    def stable_settings(self, start, end):
        """Require matching surrounding settings, with at least two interior samples."""
        left, right = bisect_left(self.tick_times, start)-1, bisect_right(self.tick_times, end)
        if left < 0 or right >= len(self.tick) or right-left < 3:
            return None
        data = self.tick[left:right+1]
        if any(b[0]-a[0] > 250_000_000 for a,b in zip(data, data[1:])):
            return None
        settings = {r[1:] for r in data}
        return settings.pop() if len(settings) == 1 else None


def match_markers(path, sample_count):
    raw = tsv(path / "qemu-raw.tsv")
    expected = "P" + "SE" * sample_count + "D"
    require("".join(r["marker"] for r in raw) == expected, "guest/WSL marker sequence does not match")
    require((path / "port.bin").read_bytes() == expected.encode("ascii"), "QEMU port bytes differ")
    require(all(int(r["before_ns"]) <= int(r["after_ns"]) for r in raw) and
            all(int(a["after_ns"]) <= int(b["before_ns"]) for a, b in zip(raw, raw[1:])),
            "host marker timestamp order differs")
    windows_path = path / "host-clock.tsv"
    windows = tsv(windows_path) if windows_path.is_file() else []
    if windows and "".join(r["marker"] for r in windows) != expected:
        windows = []  # Windows reception is supplementary; RAW remains the source-side measurement.
    return raw[1:-1], windows[1:-1] if windows else []


def read_samples(path, clocks):
    samples = tsv(path / "nsleep-samples.tsv")
    raw, windows = match_markers(path, len(samples))
    measured = []
    for n, sample in enumerate(samples):
        s = {k: int(v) for k, v in sample.items() if k != "mode"}
        mode = sample["mode"]
        require(s["length_ns"] in LENGTHS and mode in ("warmup", "relative", "absolute")
                and s["clock_id"] in CLOCK_NAMES, f"unrecognized guest sample {n}")
        require(s["mono_before_s_ns"] <= s["mono_after_s_ns"] <= s["mono_before_e_ns"]
                <= s["mono_after_e_ns"], f"guest marker order differs at {n}")
        require(s["seq"] == n+1, "missing guest sleep ordinal")
        start, end = raw[2*n:2*n+2]
        s_lo, s_hi = int(start["before_ns"]), int(start["after_ns"])
        e_lo, e_hi = int(end["before_ns"]), int(end["after_ns"])
        raw_s, raw_e = (s_lo+s_hi)//2, (e_lo+e_hi)//2
        mono_s, mono_e = clocks.interpolate(raw_s), clocks.interpolate(raw_e)
        ticks, values = clocks.sampled_ticks(s_hi, e_lo)
        if mode == "absolute":
            require(s["target_ns"] - s["clock_start_ns"] == s["length_ns"],
                    "absolute target differs from original interval")
        else:
            require(s["target_ns"] == s["length_ns"], "relative target differs")
        row = dict(s, mode=mode, clock=CLOCK_NAMES[s["clock_id"]],
                   host_s_before_ns=s_lo, host_s_after_ns=s_hi, host_e_before_ns=e_lo,
                   host_e_after_ns=e_hi, host_start_raw_ns=raw_s, host_end_raw_ns=raw_e,
                   host_start_mono_est_ns=mono_s, host_end_mono_est_ns=mono_e,
                   raw_marker_elapsed_ns=raw_e-raw_s, mono_marker_elapsed_est_ns=mono_e-mono_s,
                   host_raw_minus_mono_est_ns=(raw_e-raw_s)-(mono_e-mono_s),
                   ticks_observed=ticks, sampled_tick_values_us=values,
                   surrounding_tick_us=clocks.surrounding_tick(s_lo, e_hi),
                   guest_clock_excess_ns=s["clock_end_ns"]-s["clock_start_ns"]-s["length_ns"],
                   guest_s_marker_cost_ns=s["mono_after_s_ns"]-s["mono_before_s_ns"],
                   guest_e_marker_cost_ns=s["mono_after_e_ns"]-s["mono_before_e_ns"])
        for suffix, which in (("s", 0), ("e", 1)):
            row[f"windows_{suffix}_ns"] = int(windows[2*n+which]["host_recv_ns"]) if windows else None
        measured.append(row)
    return measured


def group_results(path, samples, clocks):
    grouped = defaultdict(list)
    for s in samples:
        if s["mode"] != "warmup":
            grouped[s["clock_id"], s["length_ns"], s["mode"]].append(s)
    results = []
    for g in tsv(path / "nsleep-groups.tsv"):
        cid, length, mode = int(g["clock_id"]), int(g["length_ns"]), g["mode"]
        seq = grouped.pop((cid, length, mode))
        require(len(seq) == int(g["count"]) == 10 and not any(x["rc"] for x in seq),
                "expected ten successful calls in measured group")
        require(all(b["iteration"] == a["iteration"] + 1 for a, b in zip(seq, seq[1:])),
                "inconsistent iteration order")
        if mode == "relative":
            elapsed = int(g["original_end_ns"]) - int(g["original_start_ns"])
            expected = cdiv(elapsed, 10) - length
            segments = [(seq[0], seq[-1])]
        else:
            elapsed = sum(s["clock_end_ns"] - s["target_ns"] for s in seq)
            expected = cdiv(elapsed, 10)
            segments = [(s, s) for s in seq]
        require(int(g["observed_sum_ns"]) == elapsed and int(g["original_mean_late_ns"]) == expected,
                "recorded group disagrees with upstream lateness arithmetic")
        low = sum(b["host_e_before_ns"] - a["host_s_after_ns"] for a, b in segments)
        high = sum(b["host_e_after_ns"] - a["host_s_before_ns"] for a, b in segments)
        raw = sum(b["host_end_raw_ns"] - a["host_start_raw_ns"] for a, b in segments)
        mono = sum(b["host_end_mono_est_ns"] - a["host_start_mono_est_ns"] for a, b in segments)
        qpc = (sum(b["windows_e_ns"] - a["windows_s_ns"] for a, b in segments)
               if seq[0]["windows_s_ns"] is not None else None)
        tick_count, values = clocks.sampled_ticks(seq[0]["host_s_after_ns"], seq[-1]["host_e_before_ns"])
        inner = cdiv(sum(x["clock_end_ns"] - x["clock_start_ns"] for x in seq),10) - length
        results.append(dict(clock_id=cid, clock=CLOCK_NAMES[cid], length_ns=length, mode=mode,
                            upstream_mean_late_ns=expected, verdict="FAIL" if expected > BOUND else "PASS",
                            guest_inner_mean_excess_ns=inner, original_minus_inner_mean_ns=expected-inner,
                            raw_marker_mean_excess_low_ns=cdiv(low,10)-length,
                            raw_marker_mean_excess_high_ns=cdiv(high,10)-length,
                            raw_marker_mean_excess_ns=cdiv(raw,10)-length,
                            mono_marker_mean_excess_est_ns=cdiv(mono,10)-length,
                            raw_minus_mono_per_sleep_est_ns=cdiv(raw-mono,10),
                            windows_receipt_mean_excess_ns=cdiv(qpc,10)-length if qpc is not None else None,
                            sampled_ticks=tick_count, sampled_tick_values_us=values))
    require(not grouped, "ungrouped measured sleeps")
    return results


def verify_tap(path, groups, samples):
    tap = (path / "nsleep-output.tap").read_text()
    marks = list(re.finditer(r"(?m)\b(not ok|ok) (\d+)\s+(# SKIP\s+)?(CLOCK_\w+)\s*$",tap))
    require([m[4] for m in marks] == list(CLOCK_NAMES.values()) and
            [int(m[2]) for m in marks] == list(range(1, 10)), "unexpected TAP clock order")
    for (cid, _), m in zip(CLOCK_NAMES.items(), marks):
        clock = [r for r in groups if r["clock_id"] == cid]
        actual = "SKIP" if m[3] else "FAIL" if m[1] == "not ok" else "PASS"
        pattern = [(length, mode) for length in LENGTHS for mode in ("relative","absolute")]
        require([(r["length_ns"], r["mode"]) for r in clock] == pattern[:len(clock)],
                "source mode/length order differs")
        failed = [r for r in clock if r["verdict"] == "FAIL"]
        if actual == "FAIL":
            require(len(failed) == 1 and failed[0] is clock[-1], "failed TAP result disagrees with group means")
            message = re.search(r"Large (rel|abs) latency: (\d+) ns\s*:\s*$", tap[:m.start()])
            require(message and int(message[2]) == failed[0]["upstream_mean_late_ns"]
                    and failed[0]["mode"].startswith(message[1]), "printed upstream error differs")
        elif actual == "PASS":
            require(not failed and len(clock) == len(pattern), "passing TAP clock has failed or missing group")
        else:
            require(not failed and (len(clock) < len(pattern)), "inconsistent unsupported clock")
        for g in clock:
            g["upstream_clock_verdict"] = actual
    original_exit = 1 if any(r["verdict"] == "FAIL" for r in groups) else 4 if not groups else 0
    require(field(path, "nsleep-status.txt") == str(original_exit), "program exit disagrees with group outcomes")
    for cid in CLOCK_NAMES:
        attempts = [r for r in samples if r["clock_id"] == cid and r["mode"] == "warmup"]
        require([r["length_ns"] for r in attempts] == list(LENGTHS[:len(attempts)]) and
                all(r["iteration"] == 0 for r in attempts), "support-call ordering differs")
        for r in attempts:
            present = any(g["clock_id"] == cid and g["length_ns"] == r["length_ns"] for g in groups)
            require((r["rc"] == 0) == present, "support-call result disagrees with subsequent test groups")
    return {m[4]: "SKIP" if m[3] else "FAIL" if m[1] == "not ok" else "PASS" for m in marks}


def write_tsv(target, rows):
    with target.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, rows[0], delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def check_countdowns(path, clocks, groups):
    """Predict the host timer's RAW duration using observed clock settings and its MONO deadline."""
    clockspec = {int(r["user_hz"]) for r in tsv(path/"host-discipline.tsv")}
    require(len(clockspec) == 1, "inconsistent host tick frequency")
    user_hz = clockspec.pop()
    timers = {(int(t["start_raw_ns"]), int(t["expire_raw_ns"])): t for t in tsv(path/"host-lapic.tsv")}
    rows = []
    for r in tsv(path/"nsleep-lapic.tsv"):
        if not r.get("host_program_raw_ns"):
            continue
        arm, fire = int(r["host_program_raw_ns"]), int(r["host_fire_raw_ns"])
        h = timers[arm,fire]
        require(int(r["cpu"]) == int(h["vcpu"]) and int(r["guest_ticks"]) == int(h["tmict_count"]),
                "LAPIC count or vCPU differs from host timer")
        due = int(h["expires_mono_ns"])
        mono_request = due-clocks.interpolate(arm)
        raw_elapsed = fire-arm
        observed_extra = raw_elapsed-mono_request
        target_shift = int(r["guest_event_minus_est_sleep_due_ns"])
        guest_request = int(r["guest_last_request_ns"])
        predicted_raw_fire = clocks.linear(due, clocks.mono, clocks.middle)
        translated = predicted_raw_fire-arm-guest_request+target_shift
        s = dict(seq=r["seq"], clock=CLOCK_NAMES[int(r["clock_id"])], mode=r["mode"], iteration=r["iteration"],
                 join_status=r["join_status"], estimated_guest_clockevent_minus_sleep_deadline_ns=target_shift,
                 guest_request_interval_ns=guest_request, predicted_from_host_deadline_ns=translated,
                 raw_arm_ns=arm, raw_fire_ns=fire,
                 programmed_host_mono_interval_est_ns=mono_request, direct_raw_countdown_ns=raw_elapsed,
                 observed_countdown_excess_est_ns=observed_extra,
                 host_mono_base_late_ns=r["host_mono_base_late_ns"],
                 observed_mono_interval_est_ns=clocks.interpolate(fire)-clocks.interpolate(arm),
                 guest_sleep_excess_ns=r["guest_late_ns"], sampled_tick_us=clocks.surrounding_tick(arm,fire),
                 freq_scaled_ppm=None, predicted_ms_per_raw_second=None,
                 predicted_extra_raw_ns=None, observed_minus_prediction_ns=None,
                 predicted_sleep_excess_from_tick_ns=None)
        settings = clocks.stable_settings(arm, fire)
        if settings is not None:
            tick, freq = settings
            # WSL's ntp_update_frequency adds scaled frequency (2^-16 ppm)
            # to the duration per raw second determined by tick_usec * USER_HZ.
            rate = (tick * user_hz + freq/65536) / 1e6
            predicted = round(mono_request * (1/rate-1))
            s.update(freq_scaled_ppm=freq, predicted_ms_per_raw_second=round(1000*rate,6),
                     predicted_extra_raw_ns=predicted, observed_minus_prediction_ns=observed_extra-predicted,
                     predicted_sleep_excess_from_tick_ns=mono_request+predicted-guest_request+target_shift)
        rows.append(s)
    if rows:
        write_tsv(path/"nsleep-tick-countdowns.tsv", rows)
        summarize_countdowns(path, rows, groups)


def average(rows, key):
    return cdiv(sum(int(r[key]) for r in rows),len(rows))


def summarize_countdowns(path, rows, groups):
    summary = []
    for g in groups:
        if g["length_ns"] != 1000000000:
            continue
        sample = [r for r in rows if r["clock"] == g["clock"] and r["mode"] == g["mode"]]
        fixed = [r for r in sample if r["predicted_sleep_excess_from_tick_ns"] is not None]
        # The relative source includes work between each individual sleep.
        # Its exact observed contribution only belongs in full group totals.
        inner = average(sample,"predicted_from_host_deadline_ns") if sample else None
        summary.append(dict(clock=g["clock"], mode=g["mode"], verdict=g["verdict"], total=10,
                            host_timers=len(sample), unique_injections=sum(r["join_status"]=="matched" for r in sample),
                            observed_original_ns=g["upstream_mean_late_ns"],
                            measured_batch_overhead_ns=g["original_minus_inner_mean_ns"],
                            observed_matched_inner_ns=average(sample,"guest_sleep_excess_ns") if sample else None,
                            estimated_matched_inner_ns=inner,
                            reconstructed_original_ns=inner+g["original_minus_inner_mean_ns"] if len(sample)==10 else None,
                            stable_settings_count=len(fixed),
                            observed_stable_inner_ns=average(fixed,"guest_sleep_excess_ns") if fixed else None,
                            tick_predicted_stable_inner_ns=average(fixed,"predicted_sleep_excess_from_tick_ns") if fixed else None))
    write_tsv(path/"nsleep-countdown-groups.tsv",summary)
    lines = ["# One-second sleep groups and the final virtual timer", "",
             "Lateness in milliseconds per sleep. Each original group contains ten sleeps. "
             "The host-deadline estimate translates the final programmed WSL MONOTONIC deadline "
             "to RAW using host clock samples. It subtracts the guest-requested final countdown "
             "and adds the signed difference between the guest's clock-event target and the sleep's "
             "estimated deadline. A reprogrammed hardware timer can target a deadline earlier than the "
             "application's sleep. Translation uses the programmed deadline independently of the observed firing time.", "",
             "| Guest clock / mode | Source mean | Timers matched | Guest inner mean, matched | "
             "Host-deadline estimate, matched | Reconstructed full source mean | "
             "Same adjtimex settings around final timer | Observed / tick-predicted mean on this subset |",
             "|---|---:|---:|---:|---:|---:|---:|---|"]
    fmt = lambda x: "—" if x is None else ms(x)
    for r in summary:
        stable = f"{fmt(r['observed_stable_inner_ns'])} / {fmt(r['tick_predicted_stable_inner_ns'])}"
        vals = [f"{r['clock']} {r['mode']}",fmt(r["observed_original_ns"]),str(r["host_timers"]),
                fmt(r["observed_matched_inner_ns"]),fmt(r["estimated_matched_inner_ns"]),
                fmt(r["reconstructed_original_ns"]),str(r["stable_settings_count"]), stable]
        lines.append("| "+" | ".join(vals)+" |")
    lines.extend(["","## Clock-rate prediction for the active host timer","",
                  "The programmed host timer duration is measured in WSL MONOTONIC. Dividing it "
                  "by the rate implied by the sampled tick and frequency predicts the duration on "
                  "WSL RAW. The table compares this prediction against the directly observed "
                  "arm-to-fire RAW interval. Times are milliseconds.","",
                  "| Sampled tick (µs) | Active timers with stable settings | "
                  "Median absolute prediction error (ms) | Maximum absolute prediction error (ms) |",
                  "|---:|---:|---:|---:|"])
    rates = defaultdict(list)
    for r in rows:
        if r["observed_minus_prediction_ns"] is not None:
            rates[r["sampled_tick_us"]].append(abs(r["observed_minus_prediction_ns"]))
    for tick, errors in sorted(rates.items()):
        lines.append(f"| {tick} | {len(errors)} | {ms(median(errors))} | {ms(max(errors))} |")
    lines.extend(["", "A reconstructed full source mean requires all ten final timers. For relative "
                  "groups it includes the independently measured original batch overhead. For the "
                  "settings-based check, the final countdown's expected RAW elapsed time is its programmed "
                  "WSL MONOTONIC duration divided by the rate implied by sampled tick and fine frequency. "
                  "The same signed deadline offset is applied. This uses at least two interior sampling "
                  "points with matching surrounding observations no more than 250 ms apart. Within the "
                  "sampling gaps an unobserved setting change remains possible. The host-deadline method "
                  "also handles observed changes by local interpolation. Both estimates retain uncertainty "
                  "from sampling, guest marker overhead and sub-millisecond delivery/scheduling.", "",
                  "[Timing for every matched timer](nsleep-tick-countdowns.tsv) · [Group-level data](nsleep-countdown-groups.tsv)"])
    (path/"nsleep-countdown-report.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


def make_report(path, groups, marks, samples):
    lines = ["# Nanosleep selftest results", "",
             f"Guest kernel `{field(path,'kernel-release.txt')}` with "
             f"`{field(path,'clocksource.txt')}` selected. Original selftest exit "
             f"`{field(path,'nsleep-status.txt')}`. All measurements are milliseconds per sleep.", "",
             "| Guest clock | TAP verdict | Group with highest original mean excess | Guest excess | "
             "WSL RAW excess | WSL MONOTONIC excess (est.) | Windows receipt excess | "
             "RAW minus MONOTONIC (est.) | Sampled tick (µs) |",
             "|---|---|---|---:|---:|---:|---:|---:|---|"]
    for clock, verdict in marks.items():
        cases = [g for g in groups if g["clock"] == clock]
        if not cases:
            lines.append(f"| {clock} | {verdict} | — | — | — | — | — | — | — |")
            continue
        selected = max(cases, key=lambda g: g["upstream_mean_late_ns"])
        case = f"{selected['mode']}, {ms(selected['length_ns'])} ms request"
        windows = selected["windows_receipt_mean_excess_ns"]
        values = [clock, verdict, case, ms(selected["upstream_mean_late_ns"]),
                  ms(selected["raw_marker_mean_excess_ns"]), ms(selected["mono_marker_mean_excess_est_ns"]),
                  ms(windows) if windows is not None else "—", ms(selected["raw_minus_mono_per_sleep_est_ns"]),
                  selected["sampled_tick_values_us"] or "—"]
        lines.append("| " + " | ".join(values) + " |")
    failures = [g for g in groups if g["verdict"] == "FAIL" and g["mode"] == "relative"]
    if failures:
        inner_failed = sum(g["guest_inner_mean_excess_ns"] > BOUND for g in failures)
        largest = max(g["original_minus_inner_mean_ns"] for g in failures)
        lines.extend(["", f"Of {len(failures)} failing relative groups, {inner_failed} still exceeded "
                      f"40 ms when averaging only the individually timed guest sleep calls. The largest "
                      f"difference from the original failing relative mean was {ms(largest)} ms. "
                      "This removes directly observed marker and inter-call time from that mean."])
    lines.extend(["", "## One-second sleeps by sampled WSL tick", "",
                  "Per-call medians across guest clocks and sleep modes, excluding support probes. "
                  "A single tick requires matching observations immediately outside and at least two "
                  "observations inside the call. These descriptive groups can contain different "
                  "clock types and virtual timer programming intervals.", "",
                  "| Sampled tick (µs) | Sleeps | Guest excess (ms) | RAW excess (ms) | WSL MONOTONIC ms per RAW second |",
                  "|---|---:|---:|---:|---:|"])
    strata = defaultdict(list)
    for s in samples:
        if s["length_ns"] == 1000000000 and s["mode"] != "warmup":
            strata[s["surrounding_tick_us"]].append(s)
    for tick, subset in sorted(strata.items()):
        guest = ms(median(r["guest_clock_excess_ns"] for r in subset))
        raw = ms(median(r["raw_marker_elapsed_ns"] - r["length_ns"] for r in subset))
        rate = median(1000*r["mono_marker_elapsed_est_ns"]/r["raw_marker_elapsed_ns"] for r in subset)
        lines.append(f"| {tick} | {len(subset)} | {guest} | {raw} | {rate:.3f} |")
    lines.extend(["", "The original selftest fails a clock when a ten-sleep mean exceeds 40 ms. It stops "
                  "that clock at its first failing group. For relative sleeps the original measures one "
                  "batch from start to finish, so the host interval runs from the first start marker "
                  "to the tenth end marker. For absolute sleeps the host estimate averages ten separate "
                  "start/end pairs. Markers enclose the sleep and its guest-side timestamp reads. "
                  "Relative batching also includes marker overhead and work between calls. "
                  "The per-sleep file records marker costs measured by the guest.", "",
                  "RAW comes from the synchronous host port writes. MONOTONIC uses interpolation "
                  "between adjacent host clock samples. The difference between these clocks covers "
                  "the whole marked interval. Establishing which portion affected a programmed timer "
                  "requires separate timer-level evidence. Windows timestamps socket receipt, including forwarding "
                  "and receiver scheduling. A missing Windows column indicates an incomplete or absent "
                  "matching receipt stream. Tick values are samples over a group, in microseconds.", "",
                  "[Original TAP](nsleep-output.tap) · [All original trial groups and host comparisons]"
                  "(nsleep-clock-groups.tsv) · [Every marked call](nsleep-clock-samples.tsv)"])
    (path/"nsleep-clock-report.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


def analyze(path):
    require(field(path,"runner-exit.txt") == "0" and
            field(path,"clocksource.txt") == field(path,"clocksource-after.txt"),
            "incomplete guest collection or changing guest clocksource")
    clocks = HostClocks(path)
    samples = read_samples(path, clocks)
    groups = group_results(path, samples, clocks)
    marks = verify_tap(path, groups, samples)
    write_tsv(path / "nsleep-clock-samples.tsv", samples)
    write_tsv(path / "nsleep-clock-groups.tsv", groups)
    make_report(path, groups, marks, samples)
    if (path/"nsleep-lapic.tsv").is_file():
        check_countdowns(path, clocks, groups)
    print(f"{path}: verified {len(samples)} calls, {len(groups)} original means and 9 TAP clock results")
    for g in groups:
        if g["verdict"] == "FAIL":
            print(f"  {g['clock']} {g['mode']} {g['length_ns']} ns: guest {ms(g['upstream_mean_late_ns'])} ms, "
                  f"host RAW {ms(g['raw_marker_mean_excess_ns'])} ms, "
                  f"WSL MONO {ms(g['mono_marker_mean_excess_est_ns'])} ms, "
                  f"RAW - MONO {ms(g['raw_minus_mono_per_sleep_est_ns'])} ms per sleep")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    args = parser.parse_args()
    analyze(args.trial)
