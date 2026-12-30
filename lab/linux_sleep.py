"""Compare nsleep-lite guest groups to local Linux QEMU marker brackets."""
from collections import Counter
from pathlib import Path
import re
from statistics import median

from . import BOUND_NS, ROOT, rows
from .linux_trace import check_clocks, load
from .sleep_diagnosis import marker_bounds

SECOND = 1_000_000_000


def _check_tap(trial, verdicts):
    tap = (trial / "nsleep-output.tap").read_bytes()
    if tap != (trial / "timers.tap").read_bytes():
        raise ValueError("nsleep TAP copies differ")
    lines = tap.decode("utf-8").splitlines()
    counts = Counter(verdicts.values())
    totals = (f"# Totals: pass:{counts['PASS']} fail:{counts['FAIL']} xfail:0 xpass:0 "
              f"skip:{counts['SKIP']} error:0")
    if lines[:2] != ["TAP version 13", "1..9"] or len(lines) != 12 or lines[-1] != totals:
        raise ValueError("unexpected nsleep TAP plan or totals")


def _detail(group):
    # Unlike set-timer-lat, nsleep-lat accepts a mean of exactly 40 ms.
    low, high = marker_bounds(group)
    failed = group["verdict"] == "FAIL"
    if low is not None and low > BOUND_NS:
        external = "corroborated" if failed else "conflict"
    elif high is not None and high <= BOUND_NS:
        external = "conflict" if failed else "corroborated"
    else:
        external = "uncertain"
    length = group["length_ns"]
    raw = length + group["raw_marker_mean_excess_ns"]
    mono = length + group["mono_marker_mean_excess_est_ns"]
    if raw <= 0 or mono <= 0:
        raise ValueError("nonpositive host marker interval")
    return dict(clock=group["clock"], mode=group["mode"], length_ns=length,
                observed_ns=group["upstream_mean_late_ns"], verdict=group["verdict"],
                assessment=group["verdict"],
                raw_lower_ns=low, raw_upper_ns=high, raw_est_ns=raw - length, external=external,
                host_mono_ms_per_raw_s=round(1000 * mono / raw, 6))


def analyze(trial: Path, *, table_dir: Path | None = None) -> dict:
    """Recompute guest means and host intervals, optionally exporting the two verified tables."""
    reader = load("analyze-nsleep-clocks.py")
    field = reader["field"]
    kernel = field(trial, "kernel-release.txt")
    boot_id = field(trial, "boot-id.txt")
    if not kernel or not boot_id or field(trial, "runner-exit.txt") != "0":
        raise ValueError("incomplete nsleep guest run")
    clocksource = field(trial, "clocksource.txt")
    if clocksource != "kvm-clock" or field(trial, "clocksource-after.txt") != clocksource:
        raise ValueError("expected a stable kvm-clock guest clocksource")
    probe = field(trial, "probe.sha256").split()
    if len(probe) != 2 or not re.fullmatch(r"[0-9a-f]{64}", probe[0]) or probe[1] != "/opt/lab/nsleep-traced":
        raise ValueError("invalid nsleep probe identity")
    tick = [arg for arg in field(trial, "kernel-cmdline.txt").split() if arg.startswith("nohz=")]
    if tick not in ([], ["nohz=off"]):
        raise ValueError("unexpected nsleep guest tick setting")

    host = reader["HostClocks"](trial)
    markers = rows(trial / "qemu-raw.tsv")
    check_clocks(host, markers)
    samples = reader["read_samples"](trial, host)
    groups = reader["group_results"](trial, samples, host)
    verdicts = reader["verify_tap"](trial, groups, samples)
    _check_tap(trial, verdicts)
    if not groups:
        raise ValueError("nsleep-lat did not measure any sleep groups")
    if [s["iteration"] for s in samples if s["mode"] != "warmup"] != list(range(1, 11)) * len(groups):
        raise ValueError("unexpected nsleep iteration numbers")

    # Per-call rates cover the actual one-second sleeps, excluding support
    # probes. The observed RAW/MONO difference is not a programmed deadline.
    rates = []
    for s in samples:
        if s["mode"] != "warmup" and s["length_ns"] == SECOND:
            if s["raw_marker_elapsed_ns"] <= 0 or s["mono_marker_elapsed_est_ns"] <= 0:
                raise ValueError("nonpositive one-second marker interval")
            if host.tick and s["ticks_observed"] < 2:
                raise ValueError("insufficient host tick samples for one-second sleep")
            rates.append(1000 * s["mono_marker_elapsed_est_ns"] / s["raw_marker_elapsed_ns"])
    details = []
    for g in groups:
        detail = _detail(g)
        if g["verdict"] == "FAIL":
            # The relative selftest times the whole loop. Retain the inner
            # reads too, so a few long sleeps can be distinguished from loop cost.
            window = [s for s in samples if s["clock"] == g["clock"] and s["mode"] == g["mode"]
                      and s["length_ns"] == g["length_ns"]]
            calls = [s["guest_clock_excess_ns"] for s in window]
            detail.update(call_excess_ns=calls, inner_mean_ns=g["guest_inner_mean_excess_ns"],
                          above_limit=sum(c > BOUND_NS for c in calls), median_ns=median(calls))
            if g["mode"] == "relative":
                # Both marker brackets are inside the relative loop's timed
                # region. Absolute groups time the inner intervals instead.
                # The guest brackets also contain VM exits and possible
                # descheduling. QEMU timestamps only its port logfile write.
                cost = sum(s["guest_s_marker_cost_ns"] + s["guest_e_marker_cost_ns"]
                           for s in window) // len(window)
                writes = sum(s[f"host_{m}_after_ns"] - s[f"host_{m}_before_ns"]
                             for s in window for m in ("s", "e")) // len(window)
                detail.update(marker_mean_ns=cost, loop_minus_inner_ns=g["original_minus_inner_mean_ns"],
                              qemu_writes_mean_ns=writes,
                              loop_minus_markers_ns=detail["observed_ns"] - cost,
                              marker_sensitive=(detail["inner_mean_ns"] <= BOUND_NS or
                                                detail["observed_ns"] - cost <= BOUND_NS))
                if detail["marker_sensitive"]:
                    detail.update(assessment="INCONCLUSIVE", external="uncertain")
        details.append(detail)
    failed = [g for g in details if g["verdict"] == "FAIL"]
    if table_dir is not None:
        if table_dir.resolve().is_relative_to(ROOT / "results"):
            raise ValueError("the published results are read-only inputs")
        reader["write_tsv"](table_dir / "nsleep-clock-samples.tsv", samples)
        reader["write_tsv"](table_dir / "nsleep-clock-groups.tsv", groups)
    uncertain = sum(g["assessment"] == "INCONCLUSIVE" for g in failed)
    status = "FAIL" if len(failed) > uncertain else "INCONCLUSIVE" if uncertain else "PASS"
    return dict(status=status, probe_status="FAIL" if failed else "PASS",
                inconclusive_groups=uncertain, kernel=kernel, boot_id=boot_id,
                probe=probe[0], setting="periodic" if tick else "default",
                clocksource=clocksource, clock_verdicts=verdicts, groups=len(groups),
                failed_groups=len(failed), externally_corroborated=sum(
                    g["external"] == "corroborated" for g in failed),
                marker_agreement=sum(g["external"] == "corroborated" for g in details),
                one_second_groups=sum(g["length_ns"] == SECOND for g in groups),
                one_second_failed=sum(g["length_ns"] == SECOND for g in failed),
                host_mono_ms_per_raw_s=round(median(rates), 6) if rates else None,
                sampled_tick_us=sorted({int(t) for g in groups for t in g["sampled_tick_values_us"].split(",") if t}),
                maximum_ns=max(g["observed_ns"] for g in details), details=details)
