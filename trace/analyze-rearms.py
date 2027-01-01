"""Replay paired WSL x86 TSC-deadline traces and retain every in-window LAPIC arm."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import runpy
from statistics import median

import oneshot_markers as markers
from analyze import BOUND, SECOND, field, require, tsv

HERE = Path(__file__).resolve().parent
SHOT = runpy.run_path(str(HERE / "analyze-oneshot.py"))
LAPIC = SHOT["lapic"]
TRACE = LAPIC["lapic"]
SIDES = ("baseline", "custom")
WINDOW = LAPIC["LIMIT"]
MS = 1_000_000


def timeline(events, cpus):
    """Keep starts that never fired too. The register event follows KVM handling."""
    recent = defaultdict(list)
    owners, tokens = {}, {}
    programs, invalid = defaultdict(list), defaultdict(list)
    expiries = defaultdict(list)
    for e in events:
        if e.name == "hrtimer_expire_entry":
            token, fn = TRACE["token_and_function"](e)
            if token:
                expiries[token].append((e.ns, int(re.search(r"\bnow=(\d+)", e.detail)[1]), fn))
            continue
        if e.tid not in cpus:
            continue
        prev = recent[e.tid]
        if e.name == "kvm_msr" and (m := LAPIC["MSR"].fullmatch(e.detail)):
            value = int(m[2], 16)
            if m[1] != "6e0" or not value or len(prev) < 2:
                invalid[e.tid].append(e.ns)
            else:
                start, state = prev
                target = TRACE["START"].search(start.detail)
                if (start.name != "hrtimer_start" or not target or target[1] != target[2]
                        or target[3] != "ABS|HARD" or state.name != "kvm_hv_timer_state"
                        or state.detail != f"vcpu_id {cpus[e.tid]} hv_timer 0"
                        or not start.ns <= state.ns <= e.ns <= start.ns + 100_000):
                    invalid[e.tid].append(e.ns)
                else:
                    token, fn = TRACE["token_and_function"](start)
                    require(token and tokens.setdefault(e.tid, (token, fn)) == (token, fn)
                            and owners.setdefault(token, e.tid) == e.tid, "ambiguous LAPIC timer identity")
                    programs[e.tid].append(dict(start=start.ns, msr=e.ns, deadline=int(target[1]),
                                                token=token, fn=fn, tsc=value))
        elif e.name == "kvm_apic" and e.detail.startswith("apic_write"):
            # A mask, mode change or count write can stop a countdown.
            invalid[e.tid].append(e.ns)
        elif e.name == "kvm_hv_timer_state" and not e.detail.endswith("hv_timer 0"):
            invalid[e.tid].append(e.ns)
        recent[e.tid] = (prev + [e])[-2:]
    return programs, invalid, expiries


def classify(a, successor, expired, interrupts, host):
    """Classify the transition only when the callback and IRQ sequence is unambiguous."""
    if not expired and not interrupts:
        if host.interpolate(successor["start"]) >= a["deadline"]:
            return "unresolved"
        return "replaced"
    if len(expired) != 1 or len(interrupts) != 1:
        return "unresolved"
    fire, now, fn = expired[0]
    irq = interrupts[0]
    if (fn != a["fn"] or now < a["deadline"] or irq.detail != "IRQ 0xec"
            or not 0 <= irq.ns - fire <= WINDOW):
        return "unresolved"
    return "expired_irq"


def chain(row, start, host, tid, streams, irqs):
    programs, invalid, expiries = streams
    stop = row["arm_raw_ns"]
    if stop < start or any(start <= t <= row["irq_raw_ns"] for t in invalid[tid]):
        return "mode_change_or_unmatched_write", []
    arms = [a for a in programs[tid] if start <= a["start"] <= stop]
    if not arms or arms[-1]["start"] != stop or arms[-1]["deadline"] != row["mono_deadline_ns"]:
        return "unmatched_last_write", []
    if any(a["msr"] > b["start"] for a, b in zip(arms, arms[1:])):
        return "ambiguous_order", []
    local = [i for i in irqs if i.tid == tid]
    steps = []
    for j, a in enumerate(arms):
        nxt = arms[j+1] if j+1 < len(arms) else None
        limit = nxt["start"] if nxt else row["irq_raw_ns"] + 1
        fired = [x for x in expiries[a["token"]] if a["start"] <= x[0] < limit]
        intr = [i for i in local if a["start"] <= i.ns < limit]
        if nxt:
            transition = classify(a, nxt, fired, intr, host)
            if transition == "unresolved":
                return "ambiguous_transition", []
        else:
            if (len(fired) != 1 or fired[0][0] != row["fire_raw_ns"] or len(intr) != 1
                    or intr[0].ns != row["irq_raw_ns"]):
                return "ambiguous_final", []
            transition = "final"
        length = a["deadline"] - host.interpolate(a["start"])
        steps.append(dict(case=row["case"], vcpu=row["vcpu"], ordinal=j+1, start_raw_ns=a["start"],
                          from_marker_ns=a["start"]-row["start_raw_ns"], msr_raw_ns=a["msr"],
                          tsc_deadline=hex(a["tsc"]), due_mono_ns=a["deadline"], countdown_ns=length,
                          nominal_target_offset_ns=a["start"]+length-row["start_raw_ns"]-SECOND,
                          outcome=transition, callback_raw_ns=fired[0][0] if fired else None,
                          irq_raw_ns=intr[0].ns if intr else None,
                          next_start_ns=nxt["start"] if nxt else None,
                          next_tsc_delta=nxt["tsc"]-a["tsc"] if nxt else None))
    return "linked", steps


def trial(path, batch, num, side):
    require(field(path, "runner-exit.txt") == "0", "guest did not complete")
    require(field(path, "guest-timer-list.txt").count("Clock Event Device: lapic-deadline") == 2,
            "expected two TSC-deadline clock event devices")
    require("nohz=off" not in field(path, "kernel-cmdline.txt"), "expected default idle policy")
    shots = SHOT["read_shots"](field(path, "timers.tap"))
    host, outer, cpus, ports, irqs, timers = LAPIC["load"](path, len(shots))
    groups = markers.read_markers(path, len(shots))
    streams = timeline(TRACE["events"](path/"host-trace.txt.gz"), cpus)
    by_cpu = {v: t for t, v in cpus.items()}
    cases, steps = [], []
    for i, ((clock, mode, late, verdict), group) in enumerate(zip(shots, groups, strict=True)):
        left, right = (int(m["before_ns"]) for m in outer[2*i:2*i+2])
        lo, hi = markers.bounds(group)
        begin, end = ports[2*i:2*i+2]
        # S before the start read is the only entry marker in older recordings.
        anchor = int(group[1]["after_ns"]) if len(group) == 4 else left
        finish = end.ns
        rate = 1000*(host.interpolate(finish)-host.interpolate(anchor))/(finish-anchor)
        uninterrupted = host.linear(host.interpolate(left)+SECOND, host.mono, host.middle) - left - SECOND
        row = dict(case=f"{batch}/{num}/{side}/{i+1:02}", batch=batch, pair=num, side=side,
                   clock=clock, mode=mode, guest_late_ns=int(late), missed=verdict=="FAILED",
                   raw_lower_ns=lo, raw_upper_ns=hi, external=markers.agreement(verdict=="FAILED", lo, hi),
                   start_raw_ns=left, end_raw_ns=right, window_start_ns=anchor, window_end_ns=finish,
                   rate_ms_per_s=round(rate, 5), tick_us=host.surrounding_tick(anchor, finish),
                   full_second_stretch_ns=uninterrupted)
        cases.append(row)
        row["status"] = LAPIC["associate"](row, cpus, irqs, timers, begin, end, host)
        if row["status"] != "candidate":
            continue
        row["status"], links = chain(row, anchor, host, by_cpu[row["vcpu"]], streams, irqs)
        if not links:
            continue
        steps.extend(links)
        replaced = [s for s in links if s["outcome"] == "replaced"]
        earlier = [s for s in links if s["outcome"] == "expired_irq"]
        final = links[-1]
        for s in links:
            s["delta_to_final_tsc"] = int(s["tsc_deadline"], 16)-int(final["tsc_deadline"], 16)
            s["delta_to_final_target_ns"] = s["nominal_target_offset_ns"]-final["nominal_target_offset_ns"]
            s["near_final"] = (abs(s["delta_to_final_tsc"]) <= 10_000 and
                               abs(s["delta_to_final_target_ns"]) <= 5_000)
            if s["near_final"]:
                s["projected_late_ns"] = host.linear(s["due_mono_ns"], host.mono, host.middle)-left-SECOND
        near = [s for s in links if s["near_final"]]
        first = near[0]
        # Independent sensitivity check relative to the start marker. It
        # doesn't select a target using the final MSR value or guest verdict.
        nominal = [s for s in links if abs(s["nominal_target_offset_ns"]) <= 2*MS]
        row.update(first_nominal_from_S_ns=nominal[0]["from_marker_ns"] if nominal else None,
                   near_writes=len(near), first_near_from_S_ns=first["from_marker_ns"],
                   near_span_ns=final["start_raw_ns"]-first["start_raw_ns"],
                   first_near_projected_ns=first["projected_late_ns"],
                   near_gain_ns=first["projected_late_ns"]-final["projected_late_ns"],
                   crossing=first["projected_late_ns"]>=BOUND>final["projected_late_ns"],
                   writes=len(links), replacements=len(replaced), expired_irq=len(earlier),
                   moved_earlier=sum(s["next_tsc_delta"] < 0 for s in replaced),
                   moved_later=sum(s["next_tsc_delta"] > 0 for s in replaced),
                   final_arm_from_S_ns=links[-1]["from_marker_ns"],
                   last_irq_from_S_ns=earlier[-1]["irq_raw_ns"]-left if earlier else None,
                   final_extended=len(links)>1 and links[-2]["outcome"]=="replaced"
                                  and links[-2]["next_tsc_delta"]>0,
                   penultimate_countdown_ns=links[-2]["countdown_ns"] if len(links)>1 else None,
                   model_error_ns=int(late)-row["deadline_late_est_ns"])
    return cases, steps


def collect(directory, label, numbers):
    cases, arms, seen, inputs = [], [], set(), {}
    for num in numbers:
        pair = directory / num
        spec = SHOT["props"](pair/"pair.txt")
        require(spec["mode"] == "default" and spec["first"] in SIDES, "expected a default pair")
        masks = []
        for side in SIDES:
            d = pair / side
            boot = field(d, "boot-id.txt")
            require(boot and boot not in seen, "missing or duplicate guest boot")
            seen.add(boot)
            host = field(d, "host-boot-id.txt")
            require(host and inputs.setdefault("host", host) == host, "mixed host boots")
            meta = SHOT["props"](d/"host-manifest.txt")
            require(meta["variant"] == side, "wrong kernel label")
            for name in ("kernel", "qemu", "image", "shim"):
                k = side if name == "kernel" else name
                digest = meta[name+"_sha256"]
                require(re.fullmatch("[a-f0-9]{64}", digest) and inputs.setdefault(k, digest) == digest,
                        "inconsistent image, kernel or QEMU hashes")
            require(inputs.setdefault("settings", meta["settings"]) == meta["settings"], "mixed QEMU settings")
            if label == "live":
                masks.append(set(map(int, field(d, "cpu-set.txt").split(","))))
                require(field(d, "port.bin") == "P"+"SseE"*12+"D", "live probe requires inner markers")
            rows, events = trial(d, label, num, side)
            cases.extend(rows)
            arms.extend(events)
        if masks:
            require(min(map(len, masks)) >= 2 and masks[0].isdisjoint(masks[1]), "invalid paired CPU masks")
    require(inputs["baseline"] != inputs["custom"], "identical kernel images")
    return cases, arms, inputs


def summarize(rows):
    good = [r for r in rows if r["status"] == "linked"]
    repeats = [r for r in good if r["near_writes"] > 1]
    out = dict(waits=len(rows), misses=sum(r["missed"] for r in rows),
               supported=sum(r["external"] == "corroborated" for r in rows),
               statuses=dict(Counter(r["status"] for r in rows)),
               guest_median_ns=median(r["guest_late_ns"] for r in rows),
               guest_max_ns=max(r["guest_late_ns"] for r in rows),
               minimum_rate=min(r["rate_ms_per_s"] for r in rows))
    if good:
        medians = ("writes", "replacements", "expired_irq", "first_near_from_S_ns", "final_arm_from_S_ns",
                   "final_mono_ns", "guest_late_ns", "stretch_est_ns", "base_late_ns", "full_second_stretch_ns")
        out["linked"] = dict(medians={k: median(r[k] for r in good) for k in medians},
                             total_writes=sum(r["writes"] for r in good),
                             total_replacements=sum(r["replacements"] for r in good),
                             total_expired_irq=sum(r["expired_irq"] for r in good),
                             repeated_targets=len(repeats),
                             first_projected_misses=sum(r["first_near_projected_ns"] >= BOUND for r in good),
                             last_projected_misses=sum(r["deadline_late_est_ns"] >= BOUND for r in good),
                             projected_recoveries=sum(r["crossing"] for r in good),
                             median_gain_if_repeated_ns=median(r["near_gain_ns"] for r in repeats) if repeats else None,
                             final_extended=sum(r["final_extended"] for r in good),
                             more_than_1ms_gained=sum(r["near_gain_ns"] > MS for r in repeats),
                             median_abs_error_ns=median(abs(r["model_error_ns"]) for r in good))
    return out


def matched(rows, qpc=None):
    pairs = defaultdict(dict)
    for r in rows:
        pairs[(r["pair"], r["clock"], r["mode"])][r["side"]] = r
    if qpc:
        bounds = runpy.run_path(str(HERE.parent/"experiments/clock-review/qpc.py"))["bounds"]
    for (n, clock, mode), pair in pairs.items():
        a, b = (pair[k] for k in SIDES)
        starts = [r["window_start_ns"] for r in (a, b)]
        ends = [r["window_end_ns"] for r in (a, b)]
        duration = max(0, min(ends)-max(starts))
        both = a["status"] == b["status"] == "linked"
        row = dict(batch=a["batch"], pair=n, clock=clock, mode=mode, baseline=a["case"], custom=b["case"],
                   linked=both, marker_overlap_ns=duration, guest_delta_ns=b["guest_late_ns"]-a["guest_late_ns"])
        if both:
            row.update(both_final_ticks_9167=all(r.get("stable_tick_us")==9167 for r in (a,b)),
                       first_near_delta_ns=b["first_near_from_S_ns"]-a["first_near_from_S_ns"],
                       countdown_delta_ns=b["final_mono_ns"]-a["final_mono_ns"],
                       stretch_delta_ns=b["stretch_est_ns"]-a["stretch_est_ns"])
        if qpc:
            # Enclose both waits, without pretending to timestamp the guest signal.
            first = max((j for j,x in enumerate(qpc) if int(x["raw_after_ns"]) < min(starts)), default=None)
            last = next((j for j,x in enumerate(qpc) if int(x["raw_before_ns"]) > max(ends)), None)
            if first is not None and last is not None:
                rates = bounds(qpc[first], qpc[last])
                row.update(qpc_first_sample=first+1, qpc_last_sample=last+1)
                for key, (low, high) in rates.items():
                    row[key+"_low"] = low
                    row[key+"_high"] = high
        yield row


def build(live, archive, separate_builds=False):
    summary, all_cases, all_arms, all_pairs = {}, [], [], []
    reference = {}
    for label, folder in (("archive", archive), ("live", live)):
        if folder is None:
            continue
        ids = (["01","02","04","06"] if label == "archive" else
               sorted(p.name for p in folder.iterdir() if p.is_dir() and re.fullmatch(r"\d+", p.name)))
        require(ids, "expected numbered pairs")
        rows, arms, inputs = collect(folder, label, ids)
        for key in ("baseline", "qemu"):
            require(reference.setdefault(key, inputs[key]) == inputs[key], "different kernels or QEMU across batches")
        different = reference.setdefault("custom", inputs["custom"]) != inputs["custom"]
        require(not different or separate_builds,
                "custom image hashes differ, check provenance before using --separate-builds")
        qpc = None
        if (folder/"qpc.tsv").exists():
            qpc = tsv(folder/"qpc.tsv")
            require(qpc and all(r["boot_id"] == inputs["host"] for r in qpc), "unrelated QPC capture")
            require(all(int(a["qpc_before_ns"]) <= int(a["qpc_after_ns"]) < int(b["qpc_before_ns"])
                        and int(a["raw_before_ns"]) <= int(a["raw_after_ns"]) < int(b["raw_before_ns"])
                        for a,b in zip(qpc, qpc[1:])), "clock observer out of order")
        pairs = list(matched(rows, qpc))
        linked = [p for p in pairs if p["linked"]]
        summary[label] = {s: summarize([r for r in rows if r["side"] == s]) for s in SIDES}
        summary[label].update(inputs=inputs, different_custom_from_archive=different, linked_pairs=len(linked),
                              overlap_pairs=sum(p["marker_overlap_ns"]>0 for p in linked),
                              stable_9167_pairs=sum(p["both_final_ticks_9167"] for p in linked),
                              custom_earlier_target=sum(p["first_near_delta_ns"]<0 for p in linked),
                              custom_longer_countdown=sum(p["countdown_delta_ns"]>0 for p in linked),
                              custom_later_signal=sum(p["guest_delta_ns"]>0 for p in linked))
        all_pairs.extend(pairs)
        all_cases.extend(rows)
        all_arms.extend(arms)
    return summary, all_cases, all_arms, all_pairs


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", type=Path, help="numbered four-marker pairs, optionally with qpc.tsv")
    p.add_argument("--archive", type=Path, help="historical results/oneshot directory")
    p.add_argument("--separate-builds", action="store_true",
                   help="allow a different custom image across batches, never pool the observations")
    p.add_argument("--out", required=True, type=Path, help="new directory for derived tables")
    args = p.parse_args()
    if args.live is None and args.archive is None:
        p.error("supply --live or --archive")
    summary, cases, steps, pairs = build(args.live, args.archive, args.separate_builds)
    args.out.mkdir(parents=True, exist_ok=False)
    for name, data in (("cases", cases), ("arms", steps), ("matched", pairs)):
        with (args.out/(name+".tsv")).open("x", encoding="utf-8", newline="") as f:
            fields = list(dict.fromkeys(k for row in data for k in row))
            w = csv.DictWriter(f, fields, delimiter="\t", lineterminator="\n")
            w.writeheader()
            w.writerows(data)
    with (args.out/"summary.json").open("x", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(summary, indent=2)+"\n")
    for label, result in summary.items():
        for side in SIDES:
            s = result[side]
            print(f"{label} {side}: {s['misses']}/{s['waits']} missed, "
                  f"{s['statuses'].get('linked', 0)} linked")


if __name__ == "__main__":
    main()
