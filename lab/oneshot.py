"""Replay one-shot studies in a fresh directory, keeping control cohorts separate."""
from collections import Counter
import json
import shutil
from statistics import median

from . import BOUND_NS, ROOT, VERSION, execute, rows, oneshot_html
from .linux_trace import load

ARCHIVE = ROOT / "results/oneshot"
IGNORE = shutil.ignore_patterns(
    "cases.tsv", "boots.tsv", "matched.tsv", "tick-writes.tsv", "oneshot-*.tsv",
    "native-cases.tsv", "native-boots.tsv", "report.*", "*.png", "pidfile-location.txt", "stop",
)


def _pairs(source):
    """A missing pair manifest must not silently remove a damaged observation."""
    pairs = []
    for child in sorted(source.iterdir()):
        if (child / "pair.txt").is_file():
            pairs.append(child)
        elif any((child / name).is_dir() for name in ("baseline", "custom", "discipline")):
            raise ValueError(f"Missing pair.txt in {child}")
    if not pairs:
        raise ValueError(f"No one-shot pairs found in {source}. Supply a study directory or one pair.")
    return pairs


def _copy_pairs(pairs, out):
    for pair in pairs:
        dest = out / pair.name
        dest.mkdir(parents=True)
        shutil.copyfile(pair / "pair.txt", dest / "pair.txt")
        for name in ("baseline", "custom", "discipline"):
            shutil.copytree(pair / name, dest / name, ignore=IGNORE)


def _prepare(source, out):
    single = (source / "pair.txt").is_file()
    if source == ARCHIVE.resolve():
        # A new user capture may be smaller. The bundled study has a known design.
        for i in range(1, 8):
            if not (source / f"{i:02}/pair.txt").is_file():
                raise ValueError(f"Missing archived one-shot pair {i:02}")
        if not (source / "activity").is_dir() or len(_pairs(source / "native")) != 4:
            raise ValueError("Incomplete archived one-shot controls")
    _copy_pairs([source] if single else _pairs(source), out)
    if not single and (source / "activity").is_dir():
        shutil.copytree(source / "activity", out / "activity", ignore=IGNORE)
    if not single and (source / "native").is_dir():
        _copy_pairs(_pairs(source / "native"), out / "native")


def _diagnose(case, lower, upper):
    """The one-shot test fails at equality. Require the entire RAW bracket to agree."""
    delay = int(case["late_ns"])
    failed = delay >= BOUND_NS
    external = load("analyze-oneshot.py")["oneshot_markers"].agreement(failed, lower, upper)
    match = case.get("lapic") or "untraced"
    stretch = model = guest_residual = model_residual = None
    if match == "candidate":
        stretch, model = int(case["stretch_est_ns"]), int(case["deadline_late_est_ns"])
        guest_residual, model_residual = delay - stretch, model - stretch
    if not failed:
        reason = "within_limit"
    elif external != "corroborated":
        reason = "raw_" + external
    elif match == "untraced":
        reason = "untraced"
    elif match != "candidate":
        reason = "no_unique_candidate"
    elif min(guest_residual, model_residual) < 0:
        reason = "negative_residual"
    elif model < BOUND_NS or max(guest_residual, model_residual) >= BOUND_NS:
        reason = "stretch_insufficient"
    else:
        reason = "host_clock_stretch"
    return dict(pair=case["pair"], guest=case["guest"], clock=case["clock"], mode=case["flags"],
                observed_ns=delay, raw_lower_ns=lower, raw_upper_ns=upper, external=external,
                match=match, reconstructed_ns=model, estimated_stretch_ns=stretch, reason=reason,
                guest_residual_ns=guest_residual, model_residual_ns=model_residual,
                diagnosis=reason if reason in ("within_limit", "host_clock_stretch") else "inconclusive")


def _evidence(root, cases):
    # Reread the actual brackets, never infer a lower bound from an outer pair.
    protocol = load("analyze-oneshot.py")["oneshot_markers"]
    markers = {}
    evidence = []
    for case in cases:
        key = case["pair"], case["guest"]
        if key not in markers:
            groups = protocol.read_markers(root / key[0] / key[1], 12)
            markers[key] = {(g[0]["before_ns"], g[-1]["before_ns"]): protocol.bounds(g)
                            for g in groups}
        start, end = case["start_raw_ns"], case["end_raw_ns"]
        lower, upper = markers[key][start, end]
        evidence.append(_diagnose(case, lower, upper))
    return evidence


def _summary(group):
    late = [int(r["late_ns"]) for r in group]
    countdowns = [int(r["final_mono_ns"]) for r in group if r.get("lapic") == "candidate"]
    return dict(cases=len(group), failed=sum(v >= BOUND_NS for v in late),
                median_ns=median(late), maximum_ns=max(late), candidates=len(countdowns),
                median_countdown_ns=median(countdowns) if countdowns else None)


def _paired(root, cases, evidence):
    settings = {}
    for treatment in ("default", "periodic"):
        # Plain removes KVM event tracing, leaving the guest idle policy unchanged.
        group = [c for c in cases if (c["treatment"] == "periodic") == (treatment == "periodic")]
        if group:
            settings[treatment] = {g: _summary([c for c in group if c["guest"] == g])
                                   for g in ("baseline", "custom")}
    failed = [e for e in evidence if e["observed_ns"] >= BOUND_NS]
    candidates = [e for e in failed if e["match"] == "candidate"]
    supported = sum(e["diagnosis"] == "host_clock_stretch" for e in failed)
    matched = rows(root / "matched.tsv")
    return dict(pairs=len({c["pair"] for c in cases}), settings=settings, cases=len(cases),
                failed=len(failed), marker_agreement=sum(e["external"] == "corroborated" for e in evidence),
                externally_corroborated=sum(e["external"] == "corroborated" for e in failed),
                outer_only=sum(e["raw_lower_ns"] is None for e in evidence),
                failed_candidates=len(candidates),
                negative_residuals=sum(min(e["guest_residual_ns"], e["model_residual_ns"]) < 0
                                       for e in candidates),
                candidates=sum(e["match"] == "candidate" for e in evidence),
                traced=sum(e["match"] != "untraced" for e in evidence),
                matched=len(matched), overlapping=sum(int(m["overlap_ns"]) > 0 for m in matched),
                clock_stretch_supported=supported, inconclusive=len(failed) - supported,
                reasons=dict(Counter(e["reason"] for e in failed)))


def _controls(out):
    controls = {}
    activity = out / "activity"
    if activity.is_dir():
        execute("trace/analyze-oneshot-activity.py", activity)
        shots = rows(activity / "oneshot-activity.tsv")
        controls["activity"] = dict(cases=len(shots), failed=sum(s["verdict"] == "FAILED" for s in shots),
                                    prior_interrupts=sum(int(s["prior_irq_count"]) for s in shots))
    native = out / "native"
    if native.is_dir():
        execute("trace/analyze-oneshot-native.py", native)
        shots = rows(native / "native-cases.tsv")
        controls["native"] = dict(cases=len(shots), failed=sum(s["verdict"] == "FAILED" for s in shots),
                                  boots=rows(native / "native-boots.tsv"))
    return controls


def markdown(report):
    p = report["paired"]
    lines = [f"# TimerLab {VERSION} | One-shot timers", "",
             f"**{report['status']}** across the included one-shot checks. "
             f"{p['failed']}/{p['cases']} marked timers reached the 40 ms limit in {p['pairs']} paired runs. "
             "Periodic timer cases in the same program are excluded.", "",
             "[Explore individual timers](report.html) | [Cases](cases.tsv) | [Boots](boots.tsv) | "
             "[Matched clocks](matched.tsv) | [Per-case diagnoses](report.json)", "",
             "| Guest ticks | Kernel | Failed | Median delay | Worst delay | Median traced countdown |",
             "| --- | --- | ---: | ---: | ---: | ---: |"]
    for name, settings in p["settings"].items():
        for guest, row in settings.items():
            tick = "Default" if name == "default" else "Periodic during idle"
            kernel = "Stock" if guest == "baseline" else "Custom"
            value = row["median_countdown_ns"]
            countdown = "Unavailable" if value is None else f"{value / 1e6:.2f} ms"
            lines.append(f"| {tick} | {kernel} | {row['failed']}/{row['cases']} | "
                         f"{row['median_ns']/1e6:.3f} ms | {row['maximum_ns']/1e6:.3f} ms | {countdown} |")
    lines.extend(["", "## What the host measurements support", "",
                  f"Host RAW bounds corroborated {p['marker_agreement']}/{p['cases']} guest verdicts. "
                  f"{p['overlapping']}/{p['matched']} outer marker intervals overlapped in time. "
                  "A matching clock and mode alone do not guarantee simultaneous measurements.", ""])
    if p["outer_only"]:
        lines.extend([f"{p['outer_only']} legacy measurements have only outer markers. "
                      "An upper bound below 40 ms can support a pass. A long outer interval can include "
                      "vCPU preemption outside the guest clock reads and cannot establish a miss.", ""])
    if p["traced"]:
        lines.append(f"The host trace identified a unique timer candidate for {p['candidates']}/{p['traced']} "
                     "traced cases. The countdown column includes only those candidates.")
    else:
        lines.append("These pairs have no KVM event traces. Timer attribution is unavailable.")
    if p["failed"]:
        lines.extend(["", f"Of {p['failed']} failures, {p['externally_corroborated']} also crossed the limit "
                      f"on the RAW lower bound. The evidence supports host clock stretch in "
                      f"{p['clock_stretch_supported']}. Attribution remains inconclusive for {p['inconclusive']}."])
        if p["failed_candidates"]:
            lines.extend(["", f"In {p['negative_residuals']}/{p['failed_candidates']} late cases with a "
                          "candidate timer, subtracting estimated stretch produced a negative residual "
                          "in the measured or modeled delay. Such estimates cannot support attribution."])
        if p["clock_stretch_supported"]:
            lines.extend(["", "For a supported case, the measured and reconstructed delays both reach 40 ms. "
                          "Subtracting the estimated time added by the adjusted clock puts both in [0, 40) ms. "
                          "This retrospective calculation holds other delays fixed. It cannot isolate a kernel option."])
    else:
        lines.extend(["", "No marked one-shot delay reached 40 ms."])
    controls = report["controls"]
    if "activity" in controls:
        a = controls["activity"]
        lines.extend(["", "## Separate stock activity trace", "",
                      f"[{a['failed']}/{a['cases']} failures](activity/oneshot-activity.tsv) with "
                      f"{a['prior_interrupts']} earlier local timer interrupts across the measured waits."])
    if "native" in controls:
        lines.extend(["", "## Original-binary controls", "",
                      "These boots ran without COM2 timing markers and are excluded from the paired chart. "
                      "[Native observations](native/native-cases.tsv)", "",
                      "| Pair | Mode | Guest | Failed | Same-CPU power callbacks (windows) |",
                      "| --- | --- | --- | ---: | ---: |"])
        for boot in controls["native"]["boots"]:
            lines.append(f"| {boot['pair']} | {boot['mode']} | {boot['guest']} | {boot['failed']}/12 | "
                         f"{boot['pm_windows'] or 'Unobserved'} |")
    return "\n".join(lines) + "\n"


def replay(source, out):
    """Regenerate all present cohorts. Never feed archived summary tables into the verdict."""
    _prepare(source, out)
    execute("trace/analyze-oneshot.py", out)
    cases = rows(out / "cases.tsv")
    evidence = _evidence(out, cases)
    paired = _paired(out, cases, evidence)
    controls = _controls(out)
    failed = paired["failed"] or any(c["failed"] for c in controls.values())
    result = dict(version=VERSION, mode="oneshot", status="FAIL" if failed else "PASS",
                  threshold_ns=BOUND_NS, paired=paired, controls=controls, evidence=evidence)
    annotated = [dict(case, diagnosis=e["diagnosis"], reason=e["reason"],
                      raw_lower_ns=e["raw_lower_ns"], raw_upper_ns=e["raw_upper_ns"])
                 for case, e in zip(cases, evidence, strict=True)]
    (out / "report.html").write_text(oneshot_html.render(annotated), encoding="utf-8")
    (out / "report.md").write_text(markdown(result), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result
