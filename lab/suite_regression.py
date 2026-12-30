"""Compare the pinned timer suite, retaining its original top-level TAP verdicts."""
from pathlib import Path
import re

from scripts.compare import field, read_pair

from .linux_trace import load


PROGRAMS = {"posix_timers", "nanosleep", "nsleep-lat", "set-timer-lat", "mqueue-lat",
            "inconsistency-check", "raw_skew", "threadtest", "rtcpie"}


def _classify(before, after):
    if before == after:
        return "unchanged"
    if after in ("SKIP", "XFAIL"):
        return "coverage_loss"
    if (before == "PASS" and after in ("FAIL", "TIMEOUT")) or (before == "FAIL" and after == "TIMEOUT"):
        return "regression"
    if before in ("FAIL", "TIMEOUT") and after == "PASS":
        return "improvement"
    return "changed"


def _shots(folder, verdict):
    if verdict in ("TIMEOUT", "SKIP", "XFAIL"):
        return None
    tap = field(folder, "timers.tap")
    parts = re.split(r"^# selftests: timers: set-timer-lat$", tap, flags=re.M)
    if len(parts) != 2:
        raise ValueError(f"{folder}: missing or duplicate set-timer-lat section")
    block = parts[1].split("\n# selftests: timers:", 1)[0]
    shots = load("analyze-oneshot.py")["read_shots"](block, prefix="# ")
    if verdict == "PASS" and any(row[3] == "FAILED" for row in shots):
        raise ValueError(f"{folder}: passing set-timer-lat contains a failed one-shot latency")
    return shots


def _one_shot(stock, custom):
    if stock is None or custom is None:
        return None
    late, recovered = [], []
    # read_shots validates all clock/mode keys in canonical order on each side.
    for before, after in zip(stock, custom, strict=True):
        if before[3] != after[3]:
            rows = late if after[3] == "FAILED" else recovered
            rows.append(dict(clock=before[0], mode=before[1],
                             baseline_ns=int(before[2]), custom_ns=int(after[2])))
    return dict(count=len(stock), baseline_failed=sum(s[3] == "FAILED" for s in stock),
                custom_failed=sum(s[3] == "FAILED" for s in custom), newly_late=late, recovered=recovered)


def evaluate(source: Path):
    """Read a raw pair of full-suite boots. Cached summaries play no role."""
    stock, custom = source / "baseline", source / "custom"
    first, second, releases, before, after = read_pair(stock, custom)
    if before.keys() != PROGRAMS:
        raise ValueError("Expected the complete nine-program timer suite")
    clock = field(stock, "clocksource.txt")
    if not clock or clock != field(custom, "clocksource.txt"):
        raise ValueError("Both guests must use the same clocksource")
    for folder, release in zip((stock, custom), releases):
        if not release or not field(folder, "boot-id.txt") or not field(folder, "kernel-version.txt"):
            raise ValueError(f"{folder}: incomplete guest identity")
        code = field(folder, "runner-exit.txt")
        if not code.isdecimal() or int(code) > 255:
            raise ValueError(f"{folder}: invalid runner exit status")
    hashes = field(stock, "test-files.sha256").splitlines()
    paths = {line[66:] for line in hashes if re.fullmatch(r"[a-f0-9]{64}  .+", line)}
    if (len(paths) != len(hashes) or not {f"timers/{p}" for p in PROGRAMS} <= paths
            or not field(stock, "selftest-source.txt")):
        raise ValueError("Incomplete selftest identity or test file hashes")

    counts = dict(regression=0, improvement=0, unchanged=0, coverage_loss=0, changed=0)
    cases = []
    for name, old in before.items():
        classification = _classify(old, after[name])
        counts[classification] += 1
        cases.append(dict(name=name, baseline=old, custom=after[name], classification=classification))
    status = "NO_REGRESSION"
    if counts["regression"]:
        status = "REGRESSION"
    elif counts["coverage_loss"] or any(
        row["baseline"] in ("SKIP", "XFAIL") and row["custom"] in ("FAIL", "TIMEOUT")
        for row in cases
    ):
        status = "INCONCLUSIVE"
    kernels = dict(baseline=dict(release=releases[0], sha256=first["kernel_sha256"]),
                   custom=dict(release=releases[1], sha256=second["kernel_sha256"]))
    stock_shots = _shots(stock, before["set-timer-lat"])
    try:
        custom_shots = _shots(custom, after["set-timer-lat"])
    except ValueError:
        # A program that crashed or misfired can fail before printing all
        # measurements. Preserve a complete top-level PASS to FAIL change.
        if (before["set-timer-lat"], after["set-timer-lat"]) != ("PASS", "FAIL"):
            raise
        custom_shots = None
    shots = _one_shot(stock_shots, custom_shots)
    program_status = status
    # A shared program failure can hide a new deadline miss. One paired boot
    # cannot establish repeatability, even when the net miss count increases.
    # Never cancel a new miss against recovery on a different clock or mode.
    if shots and shots["newly_late"] and status == "NO_REGRESSION":
        status = "INCONCLUSIVE"
    return dict(kind="suite", status=status, program_status=program_status, kernels=kernels, clocksource=clock,
                counts=counts, cases=cases, one_shot=shots)


def markdown(report):
    counts = report["counts"]
    lines = [f"Across {len(report['cases'])} timer programs, {counts['regression']} regressed, "
             f"{counts['improvement']} improved, {counts['unchanged']} stayed the same, "
             f"{counts['coverage_loss']} lost coverage and {counts['changed']} changed in other ways.",
             "", "| Program | Baseline | Candidate | Finding |", "| --- | --- | --- | --- |"]
    for row in report["cases"]:
        lines.append(f"| `{row['name']}` | {row['baseline']} | {row['custom']} | "
                     f"{row['classification'].replace('_', ' ')} |")
    lines.extend(["", "A new failure after a pass or a timeout after a pass or failure counts as a "
                  "regression. New skips and expected failures reduce coverage. A failure shared by "
                  "both kernels remains visible as unchanged. These are single-boot program outcomes. "
                  "Host timing can affect the results."])
    shots = report["one_shot"]
    if shots:
        lines.extend(["", "### One-shot detail within `set-timer-lat`", "",
                      f"The baseline missed {shots['baseline_failed']}/{shots['count']} and the candidate missed "
                      f"{shots['custom_failed']}/{shots['count']} at the 40 ms threshold."])
        if shots["newly_late"]:
            lines.extend(["", "New misses prevent a clean result even when both programs failed. "
                          "A single paired boot cannot establish a repeatable latency regression. "
                          "Repeat the paired one-shot capture with inner and outer markers. "
                          "A program regression still takes precedence."])
        for key, label in (("newly_late", "Newly late"), ("recovered", "Recovered")):
            names = ", ".join(f"`{s['clock']} {s['mode']}`" for s in shots[key])
            lines.extend(["", f"{label} ({len(shots[key])})" + (f" — {names}" if names else "")])
    else:
        lines.extend(["", "Paired one-shot details are unavailable for this suite."])
    return "\n".join(lines) + "\n"
