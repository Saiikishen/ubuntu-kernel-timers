"""Write independent functional or latency regression verdicts for paired captures."""
import json

from . import VERSION, latency_regression, linux_report, suite_regression


def evaluate(source, delta_ms=None):
    """Use only raw recordings, even if the source has saved reports."""
    if (source / linux_report.PLAN).is_file():
        capture = linux_report.read_capture(source)
        limit = latency_regression.DEFAULT_DELTA_MS if delta_ms is None else delta_ms
        return latency_regression.evaluate(capture, limit)
    if delta_ms is not None:
        raise ValueError("--delta-ms applies only to a paired Linux one-shot capture")
    if not all((source / side / "timers.tap").is_file() for side in ("baseline", "custom")):
        raise ValueError("Expected a paired Linux run or a directory with baseline and custom timer suites")
    return suite_regression.evaluate(source)


def write(out, result):
    kind = result["kind"]
    backend = latency_regression if kind == "latency" else suite_regression
    kernels = result["kernels"]
    scope = "One-shot latency" if kind == "latency" else "Selftest program outcomes"
    report = dict(version=VERSION, mode="regression", **result)
    lines = [f"# TimerLab {VERSION} | {scope}", "", f"**{result['status']}**", ""]
    same_release = kernels["baseline"]["release"] == kernels["custom"]["release"]
    for key, label in (("baseline", "Baseline"), ("custom", "Candidate")):
        kernel = kernels[key]
        identity = f"- {label} `{kernel['release']}`"
        if same_release and kernel.get("sha256"):
            identity += f" (image SHA-256 `{kernel['sha256']}`)"
        lines.append(identity)
    lines.extend(["", backend.markdown(report).rstrip(), "", "[Kernel hashes and case evidence](report.json)", ""])
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def attach(out, capture):
    """Add a separate regression report while preserving the original test verdict."""
    if capture is not None:
        if "custom" not in capture["plan"]["variants"] or "oneshot" not in capture["plan"]["workloads"]:
            return None
        result = latency_regression.evaluate(capture)
    elif (out / "comparison.md").exists():
        result = suite_regression.evaluate(out)
    else:
        return None
    folder = out / "regression"
    folder.mkdir()
    write(folder, result)
    main = out / "report.json"
    summary = json.loads(main.read_text(encoding="utf-8"))
    summary["regression"] = dict(kind=result["kind"], status=result["status"],
                                 counts=result["counts"], report="regression/report.json")
    main.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    with (out / "report.md").open("a", encoding="utf-8") as f:
        f.write(f"\n## Kernel regression check\n\n**{result['status']}** "
                f"([paired {result['kind']} report](regression/report.md)). "
                "The primary timer verdict is independent of this comparison.\n")
    return result["status"]
