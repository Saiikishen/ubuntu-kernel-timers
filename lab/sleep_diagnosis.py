"""Interpret regenerated nsleep tables for one guest, without joining unrelated boots."""
from collections import defaultdict

from . import BOUND_NS, rows


def _external(low, high, windows):
    if windows is None or low <= BOUND_NS < high:
        return "uncertain"
    if (low > BOUND_NS) != (windows > BOUND_NS):
        return "conflict"
    return "corroborated" if low > BOUND_NS else "within_limit"


def _stretch(timer):
    # Undo the guest-request subtraction and target shift in check_countdowns().
    # Compare that RAW deadline duration with the adjusted host countdown.
    # Neither duration uses the actual firing time or any post-expiry delay.
    return (int(timer["predicted_from_host_deadline_ns"]) + int(timer["guest_request_interval_ns"])
            - int(timer["estimated_guest_clockevent_minus_sleep_deadline_ns"])
            - int(timer["programmed_host_mono_interval_est_ns"]))


def _failure(marker, summary, timers):
    observed = int(marker["upstream_mean_late_ns"])
    low = int(marker["raw_marker_mean_excess_low_ns"])
    high = int(marker["raw_marker_mean_excess_high_ns"])
    receipt = marker["windows_receipt_mean_excess_ns"]
    windows = int(receipt) if receipt else None
    external = _external(low, high, windows)
    second = int(marker["length_ns"]) == 1_000_000_000
    model = stretch = None
    diagnosis = "inconclusive"
    if not second:
        reason = "Only one-second groups have linked KVM countdowns."
    elif (not summary or not summary["reconstructed_original_ns"]
          or int(summary["host_timers"]) != 10 or int(summary["total"]) != 10
          or sorted(int(t["iteration"]) for t in timers) != list(range(1, 11))):
        reason = "The group lacks ten distinct linked countdowns."
    else:
        model = int(summary["reconstructed_original_ns"])
        stretch = sum(_stretch(t) for t in timers) // 10
        if external != "corroborated":
            reason = "The two external measurements do not both establish a late group."
        elif model <= BOUND_NS:
            reason = "The modeled countdowns do not reproduce the failed verdict."
        elif max(observed, model) - stretch > BOUND_NS:
            reason = "The estimated clock stretch alone cannot account for the threshold crossing."
        else:
            diagnosis = "host_clock_stretch"
            reason = "Removing the estimated clock stretch puts both group means within the limit."
    return dict(clock=marker["clock"], mode=marker["mode"], length_ns=int(marker["length_ns"]),
                observed_ns=observed, raw_lower_ns=low, raw_upper_ns=high, windows_ns=windows,
                external=external, matched_timers=len(timers) if second else None,
                reconstructed_ns=model, estimated_stretch_ns=stretch, diagnosis=diagnosis, reason=reason)


def diagnose(path):
    """Read the verified clock groups and complete countdowns written by the analyzer."""
    summaries = {(r["clock"], r["mode"]): r for r in rows(path / "nsleep-countdown-groups.tsv")}
    timers = defaultdict(list)
    for row in rows(path / "nsleep-tick-countdowns.tsv"):
        timers[row["clock"], row["mode"]].append(row)
    groups = []
    for marker in rows(path / "nsleep-clock-groups.tsv"):
        if int(marker["upstream_mean_late_ns"]) > BOUND_NS:
            key = marker["clock"], marker["mode"]
            groups.append(_failure(marker, summaries.get(key), timers[key]))
    supported = sum(g["diagnosis"] == "host_clock_stretch" for g in groups)
    return dict(failed_groups=len(groups), groups=groups,
                externally_corroborated=sum(g["external"] == "corroborated" for g in groups),
                clock_stretch_supported=supported, inconclusive=len(groups) - supported)


def markdown(diagnosis):
    total = diagnosis["failed_groups"]
    if not total:
        return ["No measured sleep group exceeded 40 ms mean excess."]
    lines = [f"Both the WSL RAW lower bound and Windows receipts exceeded 40 ms for "
             f"{diagnosis['externally_corroborated']}/{total} failing groups. "
             f"The evidence supports host clock stretch in {diagnosis['clock_stretch_supported']}/{total}."]
    if diagnosis["inconclusive"]:
        lines.extend(["", "Inconclusive groups", ""])
    for group in diagnosis["groups"]:
        if group["diagnosis"] == "inconclusive":
            lines.append(f"- {group['clock']} {group['mode']} ({group['length_ns']} ns). {group['reason']}")
    if diagnosis["clock_stretch_supported"]:
        supported = [g for g in diagnosis["groups"] if g["diagnosis"] == "host_clock_stretch"]
        largest = max(supported, key=lambda g: g["observed_ns"])
        lines.extend(["", f"For {largest['clock']} {largest['mode']}, the guest measured "
                      f"{largest['observed_ns'] / 1e6:.3f} ms mean excess. Ten linked host deadlines "
                      f"reconstructed {largest['reconstructed_ns'] / 1e6:.3f} ms. "
                      f"The adjusted countdowns added an estimated {largest['estimated_stretch_ns'] / 1e6:.3f} ms "
                      "against RAW. Subtracting that component puts both means within 40 ms, "
                      "assuming other delays stay fixed."])
    return lines
