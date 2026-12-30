"""Replay observed events into new tables. Never consume cached verdicts."""
import json
import shutil

from . import BOUND_NS, ROOT, VERSION, execute, rows, sleep_diagnosis

ARCHIVE = ROOT / "results"
TRIALS = ("rep1", "rep2-repeat")  # rep2 stopped before the trace was complete
DERIVED = {
    "host-lapic.tsv", "delivery-wakes.tsv", "nsleep-lapic.tsv",
    "nsleep-guest-deadlines.tsv", "nsleep-tick-countdowns.tsv",
    "nsleep-countdown-groups.tsv", "nsleep-clock-groups.tsv", "nsleep-clock-samples.tsv",
    "stages.tsv", "wakes.tsv", "shared-wakes.tsv", "joined-steps.tsv", "tick-writes.tsv",
    "tracking-direct.tsv", "writer-during-sleep.tsv", "historical-join.tsv", "phc-comparison.tsv",
    "join-summary.json", "events.tsv", "summary.json", "clocks.tsv", "report.md", "report.json",
    "nsleep-countdown-report.md", "nsleep-clock-report.md", "pidfile-location.txt",
    "rate-bounds.tsv", "growth-bounds.tsv", "sync-cycles.tsv", "archived-brackets.tsv",
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def copy_inputs(src, dest):
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns(*DERIVED, "__pycache__"))


def check_archive():
    for path in ["baseline/timers.tap", "custom/timers.tap", "clock-offset/direct/samples.tsv",
                 "tick-nsleep/discipline/adjustments.txt",
                 *(f"tick-nsleep/kvm-clock/{rep}/host-trace.txt.gz" for rep in TRIALS)]:
        if not (ARCHIVE / path).stat().st_size:
            raise ValueError(f"Empty archive input: {path}")


def prepare_replay(out, full):
    check_archive()
    print("Rebuilding the two complete nsleep captures and the separate clock study...", flush=True)
    for index, rep in enumerate(TRIALS):
        copy_inputs(ARCHIVE / "tick-nsleep/kvm-clock" / rep, out / ("guest" if not index else "guest-2"))
    copy_inputs(ARCHIVE / "tick-nsleep/discipline", out / "discipline")
    copy_inputs(ARCHIVE / "clock-offset", out / "clocks")
    for name in ("baseline", "custom"):
        copy_inputs(ARCHIVE / name, out / name)
    if full:
        print("Rebuilding the repeat, wakeup, delivery, control and Windows studies...", flush=True)
        for name in ("repeats", "trace", "trace-upstream", "trace-witness", "host-delivery", "windows-ntp"):
            copy_inputs(ARCHIVE / name, out / name)
        rep = out / "repeats"
        execute("scripts/analyze-repeats.py", rep, "--clocks-tsv", rep / "clocks.tsv", save_stdout=rep / "report.md")
        execute("trace/summarize.py", out)
        root = out / "host-delivery"
        trials = [root / name for name in ("kvm-clock/rep1", "programmed/rep1", "programmed/rep2", "programmed/rep3")]
        for trial in trials:
            execute("trace/lapic-timers.py", trial)
            execute("trace/analyze-delivery.py", trial)
        execute("trace/report-delivery.py", root, *trials)
        controls = out / "controls"
        copy_inputs(ARCHIVE / "tick-nsleep/controls", controls)
        for name in ("periodic", "default"):
            execute("trace/analyze-nsleep-clocks.py", controls / name)
        execute("trace/nsleep-controls.py", controls)


def import_run(source, out):
    if (source / "nsleep-samples.tsv").is_file():
        copy_inputs(source, out / "guest")
        return
    if not (source / "guest/nsleep-samples.tsv").is_file():
        raise ValueError(f"Expected a run or complete nsleep trial in {source}")
    for name in ("guest", "guest-2", "discipline", "clocks", "baseline", "custom"):
        if (source / name).is_dir():
            copy_inputs(source / name, out / name)


def trial_summary(path):
    if not read_json(path / "host-clock.json").get("protocol_ok"):
        raise ValueError("Incomplete Windows marker protocol")
    for script in ("lapic-timers", "nsleep-lapic", "nsleep-deadlines", "analyze-nsleep-clocks"):
        execute(f"trace/{script}.py", path)
    groups = rows(path / "nsleep-countdown-groups.tsv")
    markers = rows(path / "nsleep-clock-groups.tsv")
    if not markers or any(not row["windows_receipt_mean_excess_ns"] for row in markers):
        raise ValueError("Incomplete Windows receipt measurements")
    clocks = {r["clock"]: r["upstream_clock_verdict"] for r in markers}
    matched = sum(int(r["host_timers"]) for r in groups)
    if not matched:
        raise ValueError("No one-second sleeps linked to host timers")
    complete = [r for r in groups if r["reconstructed_original_ns"]]
    errors = [abs(int(r["reconstructed_original_ns"]) - int(r["observed_original_ns"])) for r in complete]
    agree = sum((int(r["reconstructed_original_ns"]) > BOUND_NS) == (r["verdict"] == "FAIL")
                for r in complete)
    ticks = {int(r["tick_us"]) for r in rows(path / "host-clock-pairs.tsv")}
    # Reuse the one-sided marker checks. In particular, two late outer
    # marker paths cannot establish a late absolute sleep.
    diagnosis = sleep_diagnosis.diagnose(path)
    return dict(directory=path.name, kernel=(path / "kernel-release.txt").read_text().strip(),
                clocksource=(path / "clocksource.txt").read_text().strip(), clock_verdicts=clocks,
                groups=len(groups), failed_groups=sum(r["verdict"] == "FAIL" for r in groups),
                timers=matched, total_timers=sum(int(r["total"]) for r in groups),
                unique_injections=sum(int(r["unique_injections"]) for r in groups),
                reconstructed=len(complete), agreement=agree, max_error_ns=max(errors, default=None),
                sampled_tick_us=sorted(ticks), failed_all_lengths=diagnosis["failed_groups"],
                failures_above_bound_both_receivers=diagnosis["externally_corroborated"],
                diagnosis=diagnosis)


def analyze(out, mode, oneshot=None):
    guests = [out / "guest"]
    if (out / "guest-2").is_dir():
        guests.append(out / "guest-2")
    result = dict(version=VERSION, mode=mode, threshold_ns=BOUND_NS,
                  trials=[trial_summary(path) for path in guests])
    discipline = out / "discipline"
    clocks = out / "clocks"
    boot = out / "guest/host-boot-id.txt"
    host = boot.read_text().strip() if boot.exists() else None
    if host == "" or (mode == "run" and not host):
        raise ValueError("Missing WSL boot identity for the live trace")
    if discipline.exists():
        metadata = (discipline / "host.txt").read_text().splitlines()
        if host and f"boot_id={host}" not in metadata:
            raise ValueError("Guest host and tick observer are from different WSL boots")
        execute("trace/analyze-tick-writer.py", discipline, "--trial", guests[0])
        writes = rows(discipline / "tick-writes.tsv")
        result["discipline"] = dict(writes=len(writes), tasks=sorted({r["task"] for r in writes}))
    if clocks.exists():
        clock_boot = read_json(clocks / "direct/metadata.json")["boot_id"]
        if host and host != clock_boot:
            raise ValueError("Guest host and clock observer are from different WSL boots")
        execute("trace/analyze-offset-samples.py", clocks / "direct")
        historical = []
        if (clocks / "chrony/historical-journal.tsv").is_file() and discipline.exists():
            execute("trace/analyze-chrony-watch.py", clocks / "chrony", clocks / "direct")
            historical = ["--original", discipline]
        execute("trace/join-clock-offset.py", clocks, *historical)
        cross = read_json(clocks / "join-summary.json")
        cross["wall_steps"] = sum("wall-minus-monotonic" in row["flags"] for row in rows(clocks / "direct/events.tsv"))
        cross["same_boot_verified"] = bool(host and host == clock_boot)
        cross["ntp_observed"] = (clocks / "ntp/packets.tsv").is_file()
        result["clocks"] = cross
    win = out / "windows-ntp"
    if win.exists():
        execute("trace/windows-ntp-history.py", win / "history-wsl", "--archive", clocks)
        execute("trace/windows-ntp-trend.py", win)
    if (out / "baseline").exists() or (out / "custom").exists():
        execute("scripts/compare.py", out / "baseline", out / "custom", save_stdout=out / "comparison.md")
        result["comparison"] = "comparison.md"
    if oneshot is not None:
        # Separate experiments have separate pass criteria and observation windows.
        result["oneshot"] = {"report": "oneshot/report.json", "status": oneshot["status"],
                             "paired": oneshot["paired"]}
    result["failed_clocks"] = sum(v == "FAIL" for t in result["trials"] for v in t["clock_verdicts"].values())
    result["status"] = "FAIL" if result["failed_clocks"] else "PASS"
    (out / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    (out / "report.md").write_text(markdown(result, out), encoding="utf-8")
    return result["failed_clocks"] > 0


def markdown(result, out):
    trials = result["trials"]
    lines = [f"# TimerLab {VERSION} | {result['mode']}", "",
             f"**nsleep-lat {result['status']}** across {len(trials)} traced boot(s). "
             f"{result['failed_clocks']} clock test(s) failed.", "",
             "The table counts one-second sleep groups. A clock can run both relative and absolute groups. "
             "The test fails a group above 40 ms mean excess.", "",
             "| Boot | Failed groups | Final timers linked | Unique injections | Verdicts reproduced | Max error |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for t in trials:
        d = t["directory"]
        error = "n/a" if t["max_error_ns"] is None else f"{t['max_error_ns']/1e6:.3f} ms"
        lines.append(f"| [{d}]({d}/nsleep-countdown-report.md) | {t['failed_groups']}/{t['groups']} | "
                     f"{t['timers']}/{t['total_timers']} | {t['unique_injections']} | "
                     f"{t['agreement']}/{t['reconstructed']} | {error} |")
    for t in trials:
        d = t["directory"]
        fails = ", ".join(k for k, v in t["clock_verdicts"].items() if v == "FAIL") or "none"
        ticks = ", ".join(map(str, t["sampled_tick_us"])) or "unavailable"
        lines.extend(["", f"[{d} clock measurements]({d}/nsleep-clock-report.md) on "
                      f"{t['kernel']} with {t['clocksource']}. "
                      f"WSL tick samples were {ticks} microseconds."])
        if t["failed_all_lengths"]:
            lines.append(f"Failing clocks were {fails}.")
    lines.extend(["", "Reconstruction uses the matched host timer deadlines and measured guest overhead. "
                  "Only complete groups enter the agreement and error columns. Reproducing a verdict "
                  "does not establish that clock stretch caused it. The diagnosis below also checks "
                  "marker placement and the signed residuals after removing estimated stretch."])
    for t in trials:
        lines.extend(["", f"## Sleep diagnosis for {t['directory']}", "",
                      *sleep_diagnosis.markdown(t["diagnosis"])])
    lines.extend(["", "## Host clocks"])
    if "discipline" in result:
        tick = result["discipline"]
        tasks = ", ".join(tick["tasks"]) or "none recorded"
        lines.extend(["", f"The [WSL trace](discipline/tick-writes.tsv) recorded {tick['writes']} tick writes. "
                      f"Observed writers were {tasks}." if tick['writes'] else
                      "The [WSL trace](discipline/tick-writes.tsv) recorded no tick writes."])
    if "clocks" in result:
        c = result["clocks"]
        steps, w = c["steps"], c["windows"]
        lines.extend(["",
                      "Host boot IDs match." if c["same_boot_verified"] else
                      "Separate clock study. Its events cannot be assigned to these guest sleeps.", "",
                      f"Hyper-V fell inside {w['phc_within_windows_bracket']}/{w['overlap_samples']} Windows time brackets. "
                      f"The sampler detected {c['wall_steps']} wall-clock steps. "
                      f"The [kernel trace](clocks/joined-steps.tsv) recorded {steps['successful_injections']} successful time injections.",
                      f"{steps['joined_to_ntp']} injections matched NTP packets." if c["ntp_observed"]
                      else "No NTP observer was active."])
    else:
        lines.extend(["", "No separate host clock trace was supplied."])
    lines.extend(["", "Zero events describe only the observation window. Missing observers provide no evidence about clock changes."])
    if "oneshot" in result:
        paired = result["oneshot"]["paired"]
        lines.extend(["", "## Separate one-shot study", "",
                      f"{paired['failed']}/{paired['cases']} marked one-shot cases reached 40 ms. "
                      "These results have their own verdict and do not change the nsleep-lat status.",
                      "", "[Study report](oneshot/report.md) | [Explore cases](oneshot/report.html)"])
    for label, name in (("Stock and custom kernels", "comparison.md"), ("Repeat tests", "repeats/report.md"),
                        ("KVM delivery", "host-delivery/report.md"), ("Controls", "controls/report.md"),
                        ("Signal wakes", "trace/wakes.tsv"), ("Windows rate bounds", "windows-ntp/rate-bounds.tsv")):
        if (out / name).is_file():
            lines.extend(["", f"[{label}]({name})"])
    return "\n".join(lines) + "\n"
