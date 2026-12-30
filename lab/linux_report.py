"""Verify Linux boot provenance and compare like workloads against recorded WSL controls."""
import json
import re
import shlex
import shutil

from . import BOUND_NS, ROOT, VERSION, linux_shot, linux_sleep
from .linux_host import cpu_list, launch_order, validate_cpu_sets, variants_for

PLAN = "linux-host.json"
DONE = "capture-complete.txt"
PARENT = "wsl-parent.txt"
KINDS = ("wsl", "virtualized-linux", "linux-no-virtualization-detected")


def _text(folder, name):
    return (folder / name).read_text(encoding="utf-8").strip()


def read_plan(source, filename):
    p = json.loads(_text(source, filename))
    if (not isinstance(p, dict) or p.get("workloads") not in (["oneshot"], ["nsleep"], ["oneshot", "nsleep"])
            or p.get("variants") not in (["baseline"], ["baseline", "custom"])
            or p.get("setting") not in ("default", "periodic")
            or type(p.get("repeats")) is not int or not 1 <= p["repeats"] <= 99
            or type(p.get("shots_only", False)) is not bool
            or (p.get("shots_only") and (filename != PLAN or p["workloads"] != ["oneshot"]))
            or type(p.get("pair_nsleep", False)) is not bool
            or (p.get("pair_nsleep") and ("nsleep" not in p["workloads"] or p["variants"] != ["baseline", "custom"]))
            or (p["workloads"] == ["nsleep"] and p["variants"] != ["baseline"] and not p.get("pair_nsleep"))
            or not isinstance(p.get("host"), dict) or p["host"].get("kind") not in KINDS
            or not isinstance(p.get("machine"), str)):
        raise ValueError("Invalid Linux capture plan")
    if "cpu_sets" in p:
        validate_cpu_sets(p["cpu_sets"], len(p["variants"]))
    host = p["host"]
    if (not all(isinstance(host.get(k), str) and host[k].strip() for k in ("boot_id", "release", "clocksource"))
            or not (source / DONE).is_file() or _text(source, DONE) != host["boot_id"]):
        raise ValueError("Incomplete Linux run or host boot mismatch")
    if (re.search("wsl|microsoft", host["release"], re.I) or host.get("detector") == "wsl") and host["kind"] != "wsl":
        raise ValueError("Inconsistent WSL host metadata")
    virtual = host.get("hypervisor") or host.get("detector") not in (None, "none", "unavailable")
    if virtual and host["kind"] == "linux-no-virtualization-detected":
        raise ValueError("Inconsistent virtualization metadata")
    return p


def check_folders(source, plan):
    found = {d.name for d in source.iterdir() if d.is_dir()
             and re.fullmatch(r"\d+-(oneshot|nsleep)-(baseline|custom)", d.name)}
    if found != {folder for folder, _, _ in _trials(plan)}:
        raise ValueError("Guest folders do not match the Linux capture plan")
    for folder, name, variant in _trials(plan):
        mask = source / folder / "cpu-set.txt"
        if "cpu_sets" in plan:
            order = launch_order(plan, name, int(folder[:2]))
            expected = cpu_list(plan["cpu_sets"][order.index(variant)])
            if not mask.is_file() or _text(mask.parent, mask.name) != expected:
                raise ValueError(f"Missing or mismatched CPU set in {folder}")
        elif mask.exists():
            raise ValueError(f"Unexpected CPU set in {folder}")


def _plan(source):
    plan = read_plan(source, PLAN)
    check_folders(source, plan)
    return plan


def _trials(plan):
    for n in range(1, plan["repeats"] + 1):
        for name in plan["workloads"]:
            for variant in variants_for(plan, name):
                yield f"{n:02}-{name}-{variant}", name, variant


def import_capture(source, out):
    plan = _plan(source)
    for name in (PLAN, DONE, PARENT):
        if (source / name).is_file():
            shutil.copyfile(source / name, out / name)
    for folder, _, _ in _trials(plan):
        shutil.copytree(source / folder, out / folder, ignore=shutil.ignore_patterns(
            "nsleep-clock-*.tsv", "report.*", "pidfile-location.txt"))


def _inputs(folder, name):
    data = {}
    for line in _text(folder, "host-manifest.txt").splitlines():
        if not line.strip():
            continue
        key, sep, value = line.partition("=")
        if not sep or not key.strip() or key in data or not value.strip():
            raise ValueError(f"Invalid or duplicate host manifest field in {folder}")
        data[key] = value
    if name == "nsleep":
        data["image_sha256"] = data.pop("initramfs_sha256")
    for item in ("kernel", "image", "qemu", "shim"):
        if not re.fullmatch("[a-f0-9]{64}", data[item + "_sha256"]):
            raise ValueError(f"Invalid {item} digest in {folder}")
    return data


def _summary(name, result):
    shot = name == "oneshot"
    return dict(count=result["cases" if shot else "groups"],
                failed=result["failed" if shot else "failed_groups"],
                confirmed=result["externally_corroborated"], agreement=result["marker_agreement"],
                maximum_ns=result["maximum_ns"],
                rate=result["median_host_rate" if shot else "host_mono_ms_per_raw_s"],
                ticks=result["sampled_tick_us"])


def _failed_keys(name, result):
    return {(r["clock"], r["mode"], r.get("length_ns", 1_000_000_000))
            for r in result["rows" if name == "oneshot" else "details"]
            if r["verdict"] in ("FAILED", "FAIL")}


def _reference(name, variant, setting):
    if name == "oneshot":
        # Pair 07 has the default idle policy without a KVM event collector.
        folder = ROOT / "results/oneshot" / ("07" if setting == "default" else "03") / variant
    elif variant == "baseline":
        folder = ROOT / "results/tick-nsleep/controls" / setting
    else:
        return None
    if not folder.is_dir():
        return None
    reader = linux_shot if name == "oneshot" else linux_sleep
    return folder.relative_to(ROOT).as_posix(), _inputs(folder, name), reader.analyze(folder)


def _comparison(reference, name, inputs, result):
    if not reference:
        return None
    folder, meta, archived = reference
    keys = ("kernel_sha256", "image_sha256", "qemu_sha256", "shim_sha256", "settings")
    differences = [key for key in keys if meta[key] != inputs[key]]
    if archived["probe"] != result["probe"]:
        differences.append("probe")
    shared = _failed_keys(name, result) & _failed_keys(name, archived)
    return dict(source=folder, differences=differences, same_failed_cases=sorted(shared),
                **_summary(name, archived))


def _overlap(trials):
    """Count overlap of outer marker windows, not guaranteed simultaneous waits."""
    pairs = {}
    for t in trials:
        if t["workload"] == "oneshot":
            rows = t["measurement"]["rows"]
            pairs.setdefault(t["directory"][:2], {})[t["variant"]] = {
                (r["clock"], r["mode"]): (r["start_raw_ns"], r["end_raw_ns"]) for r in rows}
    output = []
    for number, pair in pairs.items():
        if "custom" not in pair:
            continue
        first, second = pair["baseline"], pair["custom"]
        if first.keys() != second.keys():
            raise ValueError("One-shot comparison has mismatched clocks or modes")
        count = sum(max(first[k][0], second[k][0]) < min(first[k][1], second[k][1]) for k in first)
        output.append(dict(round=number, overlapping=count, total=len(first)))
    return output


def read_capture(out, *, write_tables=False):
    """Validate the original boot records without trusting any cached reports."""
    plan = _plan(out)
    host = plan["host"]
    if (out / PARENT).is_file():
        host["wsl_parent"] = _text(out, PARENT)
    trials, common, references, seen = [], {}, {}, set()
    machine = plan["machine"]
    for folder, name, variant in _trials(plan):
        trial = out / folder
        boot = _text(trial, "boot-id.txt")
        if not boot or boot in seen or _text(trial, "host-boot-id.txt") != host["boot_id"]:
            raise ValueError(f"Missing, duplicate or mismatched boot in {folder}")
        seen.add(boot)
        inputs = _inputs(trial, name)
        cmdline = _text(trial, "kernel-cmdline.txt")
        flags = [arg for arg in cmdline.split() if arg.startswith("lab.shots=")]
        if flags != (["lab.shots=only"] if plan.get("shots_only") else []):
            raise ValueError(f"One-shot workload does not match the Linux capture plan in {folder}")
        if name == "oneshot":
            if inputs["variant"] != variant or not inputs["settings"].startswith(f" -machine {machine} -accel kvm "):
                raise ValueError(f"Unexpected one-shot VM settings in {folder}")
            # oneshot-vm.sh records the complete -append argument via Bash printf %q.
            settings = shlex.split(inputs["settings"])
            if settings.count("-append") != 1 or settings[-2:] != ["-append", cmdline]:
                raise ValueError(f"One-shot command line does not match the host manifest in {folder}")
            result = linux_shot.analyze(trial)
        else:
            if (inputs["workload"] != "nsleep-lite" or inputs["variant"] != variant
                    or inputs["cmdline"] != cmdline
                    or not inputs["settings"].startswith(f"{machine},kvm,")):
                raise ValueError(f"Unexpected sleep VM settings in {folder}")
            result = linux_sleep.analyze(trial, table_dir=trial if write_tables else None)
        if result["setting"] != plan["setting"]:
            raise ValueError(f"Guest idle tick mismatch in {folder}")
        for key, value in (("qemu", inputs["qemu_sha256"]), ("shim", inputs["shim_sha256"]),
                           ("kernel-" + variant, inputs["kernel_sha256"]),
                           ("image-" + name, inputs["image_sha256"]), ("probe-" + name, result["probe"]),
                           ("settings-" + name, inputs["settings"]), ("cmdline-" + name, cmdline)):
            if common.setdefault(key, value) != value:
                raise ValueError(f"Inconsistent {key} across Linux captures")
        key = name, variant
        if key not in references:
            references[key] = _reference(name, variant, plan["setting"])
        trials.append(dict(directory=folder, workload=name, variant=variant, boot_id=boot,
                           inputs=inputs, summary=_summary(name, result), measurement=result,
                           reference=_comparison(references[key], name, inputs, result)))
        if (trial / "archive-recovery.txt").is_file():
            trials[-1]["archive_recovery"] = f"{folder}/archive-recovery.txt"
    if common["kernel-baseline"] == common.get("kernel-custom"):
        raise ValueError("The comparison must use different kernel images")
    states = {t["measurement"]["status"] if t["workload"] == "nsleep" else
              "FAIL" if t["summary"]["failed"] else "PASS" for t in trials}
    status = "FAIL" if "FAIL" in states else "INCONCLUSIVE" if "INCONCLUSIVE" in states else "PASS"
    return dict(version=VERSION, mode="linux", status=status, threshold_ns=BOUND_NS, plan=plan, trials=trials,
                one_shot_pairs=_overlap(trials))


def analyze(out):
    report = read_capture(out, write_tables=True)
    (out / "report.md").write_text(markdown(report), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def _rate(summary):
    return f"{summary['rate']:.3f}" if summary["rate"] is not None else "Unavailable"


def _bounds(case):
    low, high = case["raw_lower_ns"], case["raw_upper_ns"]
    if low is None:
        return f"≤ {high/1e6:.6f}"
    if high is None:
        return f"≥ {low/1e6:.6f}"
    return f"{low/1e6:.6f} to {high/1e6:.6f}"


def markdown(report):
    plan = report["plan"]
    host = plan["host"]
    boots = len(report["trials"])
    lines = [f"# TimerLab {VERSION} | Linux/KVM", "",
             f"**{report['status']}** across {boots} guest {'boot' if boots == 1 else 'boots'}. "
             f"The host ran {host['release']} using {host['clocksource']}. "
             f"Guest machine {plan['machine']}, {plan['setting']} idle ticks.", ""]
    if host["kind"] == "wsl":
        lines.append("This is a WSL control. It cannot establish behaviour outside WSL.")
    elif host.get("wsl_parent"):
        lines.append(f"The Linux host itself ran inside WSL ({host['wsl_parent']}). "
                     "This nested comparison retains WSL underneath the Linux KVM host.")
    elif host["kind"] == "virtualized-linux":
        lines.append("The Linux host is virtualized. Outer scheduling can affect the measured intervals.")
    else:
        lines.append("No virtualization was detected on the Linux host. This check cannot verify physical hardware.")
    if plan.get("shots_only"):
        lines.extend(["", "**One-shot only.** The guest skipped periodic set-timer-lat cases. "
                      "The idle tick setting is independent of this selection."])
    if "cpu_sets" in plan:
        masks = ":".join(cpu_list(ids) for ids in plan["cpu_sets"])
        lines.extend(["", f"**CPU pinning.** The QEMU launchers requested `--pin-cpus {masks}` in launch order. "
                      "Each mask covers the entire VM and leaves the host free to schedule other tasks there."])
        if len(plan["cpu_sets"]) == 2:
            lines.append("Paired guests use the first mask for baseline and the second for custom on odd rounds, "
                         "then swap masks on even rounds. A solo guest always uses the first mask.")
    lines.extend(["", "## Observed delays", "",
                  "| Run | Probe failures | RAW corroborates failure | RAW agrees | Max excess | MONO ms per RAW s | Tick (us) |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | --- |"])
    for t in report["trials"]:
        s, folder = t["summary"], t["directory"]
        ticks = ", ".join(map(str, s["ticks"])) or "Unavailable"
        lines.append(f"| [{folder}]({folder}/timers.tap) | {s['failed']}/{s['count']} | {s['confirmed']} | "
                     f"{s['agreement']}/{s['count']} | "
                     f"{s['maximum_ns']/1e6:.3f} ms | {_rate(s)} | {ticks} |")
    for t in report["trials"]:
        if "archive_recovery" in t:
            lines.extend(["", f"**Serial export warning.** The reader removed interleaved guest diagnostics "
                          f"from {t['directory']} and verified the archive. "
                          f"[Review the recovery log]({t['archive_recovery']})."])
        if t["workload"] == "nsleep":
            m = t["measurement"]
            lines.extend(["", f"{t['directory']} had {m['one_second_failed']}/{m['one_second_groups']} "
                          "failed probe groups at one second. The table includes every measured duration. "
                          f"Instrumentation could explain {m['inconclusive_groups']} of those threshold crossings."])
    for pair in report["one_shot_pairs"]:
        lines.extend(["", f"In round {pair['round']}, {pair['overlapping']}/{pair['total']} matched one-shot "
                      "outer marker windows overlapped in host RAW time. Overlap of these windows does not "
                      "establish simultaneous guest waits."])
    lines.extend(["", "Each one-shot case fails at 40 ms or more. Each nsleep group averages ten sleeps "
                  "and fails above 40 ms. Probe counts preserve the guest verdicts. Outer markers can establish "
                  "a pass and inner markers can establish a failure. For nsleep, the relative loop has inner "
                  "markers and absolute calls have outer markers. The rate is the median for one-second measurements."])
    uncertain = sum(t["summary"]["count"] - t["summary"]["agreement"] for t in report["trials"])
    if uncertain:
        lines.extend(["", f"**Check marker overhead.** The host interval disagreed with or could not resolve "
                      f"{uncertain} guest {'verdict' if uncertain == 1 else 'verdicts'}. "
                      "A single bound can leave the guest verdict unresolved."])
    if report["status"] == "FAIL" or uncertain:
        lines.extend(["", "## Failures and marker discrepancies", "",
                      "| Run | Clock | Mode | Request (ns) | Guest (ms) | Probe | RAW bounds (ms) | Host check | MONO ms per RAW s |",
                      "| --- | --- | --- | ---: | ---: | --- | ---: | --- | ---: |"])
        for t in report["trials"]:
            key = "rows" if t["workload"] == "oneshot" else "details"
            for case in t["measurement"][key]:
                if case["verdict"] in ("FAIL", "FAILED") or case["external"] != "corroborated":
                    lines.append(f"| {t['directory']} | {case['clock']} | {case['mode']} | "
                                 f"{case.get('length_ns', 1_000_000_000)} | {case['observed_ns']/1e6:.6f} | "
                                 f"{case['verdict']} | {_bounds(case)} | "
                                 f"{case['external']} | {case['host_mono_ms_per_raw_s']:.3f} |")
    for t in report["trials"]:
        if t["workload"] == "nsleep" and t["summary"]["failed"]:
            lines.extend(["", f"### Inside the failed groups in {t['directory']}", "",
                          "The selftest uses the group mean. Inner reads surround individual calls. "
                          "Relative groups also include time spent between calls.", "",
                          "| Clock | Mode | Request (ns) | Calls above 40 ms | Inner mean | Median | Slowest |",
                          "| --- | --- | ---: | ---: | ---: | ---: | ---: |"])
            for g in t["measurement"]["details"]:
                if g["verdict"] == "FAIL":
                    lines.append(f"| {g['clock']} | {g['mode']} | {g['length_ns']} | {g['above_limit']}/10 | "
                                 f"{g['inner_mean_ns']/1e6:.3f} ms | {g['median_ns']/1e6:.3f} ms | "
                                 f"{max(g['call_excess_ns'])/1e6:.3f} ms |")
            for g in t["measurement"]["details"]:
                if g.get("marker_sensitive"):
                    lines.extend(["", f"**INCONCLUSIVE due to marker overhead.** For {g['clock']} relative "
                                  f"({g['length_ns']} ns), the loop exceeded the inner mean by "
                                  f"{g['loop_minus_inner_ns']/1e6:.3f} ms per call. The two marker brackets "
                                  f"averaged {g['marker_mean_ns']/1e6:.3f} ms per call. Subtracting them gives "
                                  f"{g['loop_minus_markers_ns']/1e6:.3f} ms of excess. QEMU's two port logfile "
                                  f"writes averaged {g['qemu_writes_mean_ns']/1e6:.3f} ms combined. Guest brackets "
                                  "also span VM exits, emulation and scheduling. The capture cannot apportion "
                                  "those costs or predict a run without markers."])
            lines.extend(["", f"[Individual sleeps]({t['directory']}/nsleep-clock-samples.tsv)"])
    lines.extend(["", "## Comparison with recorded WSL runs", "",
                  "| Run | WSL failures | WSL rate | Same failed cases | Different inputs |",
                  "| --- | ---: | ---: | ---: | --- |"])
    for t in report["trials"]:
        ref = t["reference"]
        if ref:
            lines.append(f"| {t['directory']} | {ref['failed']}/{ref['count']} | {_rate(ref)} | "
                         f"{len(ref['same_failed_cases'])} | {', '.join(ref['differences']) or 'None recorded'} |")
        else:
            lines.append(f"| {t['directory']} | No matching capture | — | — | — |")
    lines.extend(["", "Shared failures match clock, mode and duration. The WSL one-shot reference uses pair "
                  "07 for default ticks or 03 for periodic ticks. The WSL sleep control ran the stock guest alone. "
                  "A second guest changes the load. Even matching binaries do not guarantee matching CPU features "
                  "or scheduling.", "",
                  "RAW is a second interval measurement on the Linux host. Marker overhead, nested clocks and "
                  "scheduling can affect it. This mode does not trace KVM deadlines or collect Windows receipts. "
                  "A similar delay alone cannot identify its cause.", "",
                  "[Per-case evidence and capture identities](report.json)"])
    return "\n".join(lines) + "\n"
