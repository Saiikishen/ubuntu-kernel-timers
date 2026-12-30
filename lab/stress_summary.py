"""Describe one-shot delays under guest load relative to the same kernel at idle."""
from statistics import median

from . import BOUND_NS, VERSION


MS = 1_000_000
RATE_TOLERANCE = 5  # ms per RAW second
LABEL = {"idle": "Idle", "cpu": "CPU", "memory": "Memory", "io": "File I/O",
         "baseline": "Stock", "custom": "Custom"}


def _delays(rows):
    values = sorted(row["observed_ns"] for row in rows)
    return dict(count=len(values), failed=sum(ns >= BOUND_NS for ns in values),
                median_ns=median(values), p95_ns=values[(95 * len(values) - 1) // 100],
                maximum_ns=values[-1])


def _index(trials):
    indexed = {}
    for trial in trials:
        for row in trial["measurement"]["rows"]:
            key = trial["round"], row["clock"], row["mode"]
            if key in indexed:
                raise ValueError("Duplicate stress wait for round, clock and mode")
            indexed[key] = row
    return indexed


def _match(idle, loaded):
    if idle.keys() != loaded.keys():
        raise ValueError("Stress waits do not match the idle rounds, clocks and modes")
    pairs = []
    for (number, clock, mode), row in loaded.items():
        reference = idle[number, clock, mode]
        before, after = reference["observed_ns"], row["observed_ns"]
        rates = (1000, reference["host_mono_ms_per_raw_s"], row["host_mono_ms_per_raw_s"])
        rate_ok = max(rates) - min(rates) <= RATE_TOLERANCE
        raw_ok = reference["external"] == row["external"] == "corroborated"
        # Two upper bounds may confirm two passes, but subtracting them
        # establishes neither the sign nor the size of the change.
        bounded = row["raw_lower_ns"] is not None and reference["raw_lower_ns"] is not None
        pairs.append(dict(round=number, clock=clock, mode=mode, delta_ns=after - before,
                          idle_ns=before, loaded_ns=after,
                          raw_delta_low_ns=row["raw_lower_ns"] - reference["raw_upper_ns"] if bounded else None,
                          raw_delta_high_ns=row["raw_upper_ns"] - reference["raw_lower_ns"] if bounded else None,
                          newly_late=before < BOUND_NS <= after, recovered=after < BOUND_NS <= before,
                          rate_ok=rate_ok, raw_ok=raw_ok, eligible=bounded and rate_ok and raw_ok))
    return pairs


def summarize(plan, trials):
    summary, comparisons = [], []
    for variant in plan["variants"]:
        groups = {profile: [] for profile in plan["profiles"]}
        for trial in trials:
            if trial["variant"] == variant:
                groups[trial["profile"]].append(trial)
        idle = _index(groups["idle"])
        for profile, boots in groups.items():
            if sorted(t["round"] for t in boots) != list(range(1, plan["repeats"] + 1)):
                raise ValueError("Incomplete or duplicate stress rounds")
            waits = idle if profile == "idle" else _index(boots)
            if not waits:
                raise ValueError("Missing stress measurements")
            pairs = [] if profile == "idle" else _match(idle, waits)
            if pairs:
                comparisons.append(dict(profile=profile, variant=variant, pairs=pairs))
            eligible = [p["delta_ns"] for p in pairs if p["eligible"]]
            rows = waits.values()
            lower = [r["raw_lower_ns"] for r in rows]
            summary.append(dict(
                variant=variant, profile=profile, kernel=boots[0]["measurement"]["kernel"],
                **_delays(rows),
                median_local_interrupts=median(t["local_interrupts"] for t in boots),
                median_raw_lower_ns=median(lower) if None not in lower else None,
                median_raw_upper_ns=median(r["raw_upper_ns"] for r in rows),
                marker_agreement=sum(r["external"] == "corroborated" for r in rows),
                median_host_rate=median(r["host_mono_ms_per_raw_s"] for r in rows),
                median_delta_ns=median(p["delta_ns"] for p in pairs) if pairs else None,
                newly_late=sum(p["newly_late"] for p in pairs),
                recovered=sum(p["recovered"] for p in pairs),
                eligible=len(eligible), eligible_delta_ns=median(eligible) if eligible else None))
    return dict(mode="stress", version=VERSION, threshold_ns=BOUND_NS,
                status="FAIL" if any(s["failed"] for s in summary) else "PASS",
                plan=plan, trials=trials, summary=summary, comparisons=comparisons)


def _activity(load):
    if load is None:
        return "— | — | —"
    seconds = (load["stop_ns"] - load["ready_ns"]) / 1e9
    total = load["work0"] + load["work1"]
    unit, divisor = {"cpu": ("M iterations", 1_000_000),
                     "memory": ("GiB swept", 2**30), "io": ("GiB read + written", 2**30)}[load["profile"]]
    return f"{seconds:.2f} s | {load['cpu_seconds_per_second']:.3f} | {total/divisor:,.2f} {unit}"


def markdown(report):
    plan, summary = report["plan"], report["summary"]
    host = plan["host"]
    total = sum(s["count"] for s in summary)
    missed = sum(s["failed"] for s in summary)
    lines = [
        f"# TimerLab {report['version']} | Timer delays under load", "",
        f"**{report['status']}** · {missed} of {total} one-second waits were at least 40 ms late "
        f"across {len(report['trials'])} guest boots.", "",
        f"Host `{host['release']}` ({host['kind']}, `{host['clocksource']}`). "
        f"Guest tick setting `{plan['setting']}`.", "",
    ]
    for s in summary:
        if s["profile"] == "idle":
            lines.append(f"- {LABEL[s['variant']]} kernel `{s['kernel']}`")
    lines.extend(["", "## Guest delay beyond one second", "",
                  "| Kernel | Load | Misses | Median ms | P95 ms | Worst ms | RAW median bounds ms | RAW agrees | Host rate |",
                  "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for s in summary:
        lower, upper = s["median_raw_lower_ns"], s["median_raw_upper_ns"]
        bounds = (f"Upper only {upper/MS:.3f}" if lower is None else
                  f"{lower/MS:.3f} to {upper/MS:.3f}")
        lines.append(f"| {LABEL[s['variant']]} | {LABEL[s['profile']]} | {s['failed']}/{s['count']} | "
                     f"{s['median_ns']/MS:.3f} | {s['p95_ns']/MS:.3f} | {s['maximum_ns']/MS:.3f} | "
                     f"{bounds} | "
                     f"{s['marker_agreement']}/{s['count']} | {s['median_host_rate']:.3f} |")
    lines.extend(["", "The table pools all rounds. P95 uses nearest rank. Host RAW bounds use outer markers "
                  "for the upper bound and inner markers for the lower bound. Legacy recordings have only "
                  "an upper bound, which can support a pass but cannot establish a miss. RAW agreement counts "
                  "corroborated deadlines. Host rate is median MONOTONIC milliseconds per RAW second.",
                  "", "## Matched change from idle", "",
                  "Each difference is the loaded guest delay minus the idle guest delay for the same kernel, "
                  "round, clock and mode. The table takes the median of those guest differences.",
                  "", "| Kernel | Load | Median change ms | New misses | Recovered | Eligible pairs | Eligible median change ms |",
                  "| --- | --- | ---: | ---: | ---: | ---: | ---: |"])
    for s in summary:
        if s["profile"] != "idle":
            delta = s["eligible_delta_ns"]
            filtered = "—" if delta is None else f"{delta/MS:+.3f}"
            lines.append(f"| {LABEL[s['variant']]} | {LABEL[s['profile']]} | {s['median_delta_ns']/MS:+.3f} | "
                         f"{s['newly_late']} | {s['recovered']} | {s['eligible']}/{s['count']} | {filtered} |")
    lines.extend(["", "Eligible pairs require two-sided RAW bounds for both waits, agreement on both deadline "
                  f"verdicts and host rates within {RATE_TOLERANCE} ms "
                  "per RAW second of 1,000 and each other. Idle and loaded waits ran in different boots. "
                  "Clock adjustments, scheduling and changes in guest idle time can affect the differences. "
                  "A dash means no eligible pairs. Host change bounds in JSON are null without inner markers. "
                  "Even with both bounds, a range spanning zero cannot establish the direction of change.",
                  "", "## Individual boots", "",
                  "| Round | Kernel | Load | Misses | Median ms | Worst ms | Local interrupts | Load duration | CPU s/s | Work by both workers |",
                  "| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for trial in report["trials"]:
        d = _delays(trial["measurement"]["rows"])
        lines.append(f"| {trial['round']} | {LABEL[trial['variant']]} | "
                     f"[{LABEL[trial['profile']]}]({trial['directory']}/timers.tap) | "
                     f"{d['failed']}/{d['count']} | {d['median_ns']/MS:.3f} | {d['maximum_ns']/MS:.3f} | "
                     f"{trial['local_interrupts']:,} | {_activity(trial['load'])} |")
    lines.extend(["", "Local interrupts are the change in the guest LOC counters across both vCPUs. "
                  "The counters cover the whole test, including the time between waits. "
                  "Load duration starts when both workers are ready. The idle control has no load workers. "
                  "CPU s/s sums both workers' CPU time per elapsed second. A value near 2 means both "
                  "vCPUs stayed busy. File operations and memory sweeps also consume CPU time."])
    if "memory" in plan["profiles"]:
        lines.extend(["", "Each memory worker touches one word per cache line in a private 96 MiB region. "
                      "The work counter measures the span swept across repeated passes."])
    if "io" in plan["profiles"]:
        lines.extend(["", "File I/O uses 4 KiB writes and reads on guest tmpfs. This exercises kernel file "
                      "operations in memory and cannot measure physical disk latency."])
    lines.extend(["", "[Interactive comparison](report.html) · "
                  "[Individual waits, worker counters and matched differences](report.json)"])
    return "\n".join(lines) + "\n"
