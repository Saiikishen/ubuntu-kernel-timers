"""Screen repeated paired one-shot waits for reproducible latency changes."""
from collections import Counter, defaultdict
from statistics import median

from . import BOUND_NS

MIN_ROUNDS = 3
DEFAULT_DELTA_MS = 2
MAX_RATE_ERROR = 5  # adjusted ms per RAW second, compared to 1000 and between guests


def _effect(new_failure, recovered, delta, limit):
    if new_failure or delta >= limit:
        return "regression"
    if recovered or delta <= -limit:
        return "improvement"
    return "unchanged"


def _pair(number, stock, custom, limit, tolerance):
    # Each signed change is custom minus stock for the SAME clock, mode and round.
    baseline_late = stock["verdict"] == "FAILED"
    custom_late = custom["verdict"] == "FAILED"
    new = custom_late and not baseline_late
    recovered = baseline_late and not custom_late
    delta = custom["observed_ns"] - stock["observed_ns"]
    observed = _effect(new, recovered, delta, limit)
    rates = [s["host_mono_ms_per_raw_s"] for s in (stock, custom)]
    reasons = []
    # A pair of outer markers can corroborate a pass. It cannot bound
    # the difference between two waits or prove that they overlapped.
    lower = upper = overlap = None
    if any(s.get(k) is None for s in (stock, custom)
           for k in ("raw_lower_ns", "start_raw_latest_ns", "end_raw_earliest_ns")):
        reasons.append("missing_inner_markers")
    else:
        lower = custom["raw_lower_ns"] - stock["raw_upper_ns"]
        upper = custom["raw_upper_ns"] - stock["raw_lower_ns"]
        start = max(s["start_raw_latest_ns"] for s in (stock, custom))
        end = min(s["end_raw_earliest_ns"] for s in (stock, custom))
        overlap = max(0, end - start)
        if not overlap:
            reasons.append("no_overlap")
    if max(abs(r - 1000) for r in rates) > tolerance:
        reasons.append("host_clock")
    if abs(rates[1] - rates[0]) > tolerance:
        reasons.append("rate_mismatch")
    if any(s["external"] != "corroborated" for s in (stock, custom)):
        reasons.append("raw_verdict")
    # For a threshold crossing, both RAW verdicts already establish the change.
    # Otherwise the full RAW delta interval must support the guest classification.
    elif lower is not None and any(_effect(new, recovered, d, limit) != observed for d in (lower, upper)):
        reasons.append("raw_delta")
    return dict(round=number, baseline_ns=stock["observed_ns"], custom_ns=custom["observed_ns"],
                delta_ns=delta, raw_lower_delta_ns=lower, raw_upper_delta_ns=upper,
                baseline_failed=baseline_late, custom_failed=custom_late, newly_late=new,
                recovered=recovered, overlap_ns=overlap, baseline_rate=rates[0],
                custom_rate=rates[1], observed=observed, exclusions=reasons)


def _case(clock, mode, pairs):
    n = len(pairs)
    votes = Counter(p["observed"] for p in pairs if not p["exclusions"])
    # Keep excluded pairs in the denominator. A noisy comparison cannot win
    # by selecting a single clean measurement from several guest boots.
    result = "inconclusive"
    if n >= MIN_ROUNDS:
        for effect, count in votes.items():
            if 3 * count >= 2 * n:
                result = effect
    # A minority slowdown cannot prove a regression, but it can contradict a
    # clean result. Keep even excluded new misses visible for remeasurement.
    if result in ("unchanged", "improvement") and (
            votes["regression"] or any(p["newly_late"] for p in pairs)):
        result = "inconclusive"
    return dict(name=f"{clock} {mode}", clock=clock, mode=mode, classification=result,
                median_delta_ns=median(p["delta_ns"] for p in pairs),
                baseline_median_ns=median(p["baseline_ns"] for p in pairs),
                custom_median_ns=median(p["custom_ns"] for p in pairs),
                votes=dict(votes), pairs=pairs)


def evaluate(capture, delta_ms=DEFAULT_DELTA_MS):
    """Consume a freshly validated linux_report.read_capture result."""
    plan = capture["plan"]
    if plan["variants"] != ["baseline", "custom"] or "oneshot" not in plan["workloads"]:
        raise ValueError("Latency regression needs a paired one-shot capture. Run with --compare.")
    if type(delta_ms) is not int or delta_ms <= 0:
        raise ValueError("Use a positive integer for --delta-ms")
    tolerance = min(MAX_RATE_ERROR, delta_ms / 2)
    kernels, rounds, by_case = {}, {}, defaultdict(list)
    for trial in capture["trials"]:
        if trial["workload"] != "oneshot":
            continue
        variant, measurement = trial["variant"], trial["measurement"]
        kernel = dict(release=measurement["kernel"], sha256=trial["inputs"]["kernel_sha256"])
        if kernels.setdefault(variant, kernel) != kernel:
            raise ValueError("Inconsistent kernel identity between rounds")
        number = int(trial["directory"].split("-", 1)[0])
        batch = rounds.setdefault(number, {})
        rows = {(r["clock"], r["mode"]): r for r in measurement["rows"]}
        if variant in batch or len(rows) != 12 or len(measurement["rows"]) != 12:
            raise ValueError("Expected 12 unique clocks and modes per guest in each round")
        batch[variant] = rows

    expected = None
    for number in range(1, plan["repeats"] + 1):
        batch = rounds.get(number, {})
        if set(batch) != {"baseline", "custom"}:
            raise ValueError(f"Missing one-shot pair in round {number}")
        stock, custom = batch["baseline"], batch["custom"]
        if expected is None:
            expected = stock.keys()
        if stock.keys() != expected or custom.keys() != expected:
            raise ValueError("Different clock or mode in one-shot comparison")
        for key in stock:
            by_case[key].append(_pair(number, stock[key], custom[key], delta_ms * 1_000_000, tolerance))

    cases = [_case(*key, pairs) for key, pairs in by_case.items()]
    counts = Counter(regression=0, improvement=0, unchanged=0, inconclusive=0)
    counts.update(c["classification"] for c in cases)
    status = ("REGRESSION" if counts["regression"] else
              "INCONCLUSIVE" if counts["inconclusive"] else "NO_REGRESSION")
    samples = [p for c in cases for p in c["pairs"]]
    totals = {key: sum(p[key] for p in samples)
              for key in ("baseline_failed", "custom_failed", "newly_late", "recovered")}
    excluded = Counter(reason for p in samples for reason in p["exclusions"])
    return dict(kind="latency", status=status, kernels=kernels, counts=dict(counts), cases=cases,
                host=plan["host"], setting=plan["setting"], rounds=plan["repeats"],
                policy=dict(delta_ms=delta_ms, threshold_ns=BOUND_NS, min_rounds=MIN_ROUNDS,
                            votes_required=(2 * plan["repeats"] + 2) // 3,
                            max_rate_error_ms_per_raw_s=tolerance),
                measurements=dict(total=len(samples), eligible=sum(not p["exclusions"] for p in samples),
                                  excluded_by_reason=dict(excluded), **totals))


def markdown(report):
    m, policy, counts = report["measurements"], report["policy"], report["counts"]
    rounds, host = report["rounds"], report["host"]
    lines = [
        f"Across {rounds} paired rounds, the baseline guest reported **{m['baseline_failed']}/{m['total']}** "
        f"missed deadlines and the candidate guest reported **{m['custom_failed']}/{m['total']}**. "
        f"{m['newly_late']} newly late, {m['recovered']} recovered.", "",
        f"Of {len(report['cases'])} clock and mode combinations, {counts['regression']} regressed, "
        f"{counts['improvement']} improved, {counts['unchanged']} stayed the same and "
        f"{counts['inconclusive']} were inconclusive.", "",
        f"Host {host['kind']} ({host['release']}), {report['setting']} guest ticks. "
        f"{m['eligible']}/{m['total']} paired waits met the evidence requirements.", "",
        "## Per-clock results", "",
        "Medians include every round. The delta is the median of the differences within each pair "
        "(candidate minus baseline). Positive values mean the candidate guest reported more delay.", "",
        "| Clock and mode | Baseline ms | Candidate ms | Delta ms | Eligible rounds | Slowdown votes | Finding |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for case in report["cases"]:
        lines.append(f"| {case['name']} | {case['baseline_median_ns']/1e6:.3f} | "
                     f"{case['custom_median_ns']/1e6:.3f} | {case['median_delta_ns']/1e6:+.3f} | "
                     f"{sum(case['votes'].values())}/{rounds} | {case['votes'].get('regression', 0)} | "
                     f"{case['classification']} |")
    lines.extend(["", "## How to interpret the result", "",
                  f"A newly missed 40 ms limit or at least {policy['delta_ms']} ms extra delay counts as a "
                  "slowdown. The reverse counts as an improvement. Only overlapping waits with supporting "
                  "host RAW bounds from both inner and outer markers can vote. The adjusted clock rates must be within "
                  f"{policy['max_rate_error_ms_per_raw_s']:g} ms per RAW second of 1,000 and each other.", "",
                  f"At least {MIN_ROUNDS} rounds are required. At least two thirds of all rounds must agree "
                  "for each clock and mode. An isolated eligible slowdown or any newly missed deadline, even "
                  "in an excluded pair, prevents a clean result for that case. "
                  "This screen identifies repeatable changes under these conditions. "
                  "It cannot establish which kernel change caused them."])
    if host.get("wsl_parent"):
        lines.extend(["", "The Linux host ran inside WSL. The outer host can affect these measurements."])
    if rounds < MIN_ROUNDS:
        lines.extend(["", f"**Too few rounds.** Rerun with `--compare --repeat {MIN_ROUNDS}` or more."])
    reasons = m["excluded_by_reason"]
    if reasons:
        lines.extend(["", "Exclusions can overlap. " + ", ".join(
            f"{key.replace('_', ' ')} ({value})" for key, value in sorted(reasons.items())) + "."])
    if m["newly_late"] or m["recovered"]:
        lines.extend(["", "## Changes at the 40 ms limit", "",
                      "| Round | Clock and mode | Baseline ms | Candidate ms | Host rate, baseline / candidate | Exclusions |",
                      "| ---: | --- | ---: | ---: | ---: | --- |"])
        for case in report["cases"]:
            for p in case["pairs"]:
                if p["newly_late"] or p["recovered"]:
                    lines.append(f"| {p['round']} | {case['name']} | {p['baseline_ns']/1e6:.3f} | "
                                 f"{p['custom_ns']/1e6:.3f} | {p['baseline_rate']:.3f} / "
                                 f"{p['custom_rate']:.3f} | {', '.join(p['exclusions']) or 'None'} |")
    return "\n".join(lines)
