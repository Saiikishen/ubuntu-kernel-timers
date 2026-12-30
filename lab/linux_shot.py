"""Check one Linux/KVM set-timer-lat boot using the guest and host RAW markers."""
from pathlib import Path
import re
from statistics import median

from .linux_trace import check_clocks, load


def _case(shot, group, host, protocol):
    clock, mode, late, verdict = shot
    start_lo = int(group[0]["before_ns"])
    end_lo = int(group[-1]["before_ns"])
    lower, upper = protocol.bounds(group)
    external = protocol.agreement(verdict == "FAILED", lower, upper)

    # Keep the same before-to-before rate estimator as the paired WSL study.
    elapsed = end_lo - start_lo
    mono = host.interpolate(end_lo) - host.interpolate(start_lo)
    ticks, values = host.sampled_ticks(start_lo, end_lo)
    if elapsed <= 0 or mono <= 0 or (host.tick and ticks < 2):
        raise ValueError("insufficient clock samples for one-shot interval")
    return dict(clock=clock, mode=mode, observed_ns=int(late), verdict=verdict,
                start_raw_ns=start_lo, end_raw_ns=end_lo, raw_lower_ns=lower, raw_upper_ns=upper,
                start_raw_latest_ns=int(group[1]["after_ns"]) if lower is not None else None,
                end_raw_earliest_ns=int(group[2]["before_ns"]) if lower is not None else None,
                external=external, host_mono_ms_per_raw_s=round(1000 * mono / elapsed, 4),
                sampled_tick_us=[int(tick) for tick in values.split(",") if tick])


def analyze(trial: Path, *, profile=None) -> dict:
    """Return the 12 one-shot results. No KVM trace means no timer attribution."""
    reader = load("analyze-oneshot.py")
    field, require, clocks = reader["field"], reader["require"], reader["clocks"]
    require(field(trial, "runner-exit.txt") == "0", "incomplete one-shot guest run")
    for name in ("clocksource.txt", "clocksource-after.txt"):
        require(field(trial, name) == "kvm-clock", "unexpected one-shot clocksource")
    kernel = field(trial, "kernel-release.txt")
    require(kernel, "missing one-shot kernel release")
    probe = field(trial, "probe.sha256").split()
    require(len(probe) == 2 and re.fullmatch(r"[0-9a-f]{64}", probe[0]) and
            probe[1] == "/opt/lab/oneshot-traced", "invalid one-shot probe identity")
    cmdline = field(trial, "kernel-cmdline.txt").split()
    tick = [arg for arg in cmdline if arg.startswith("nohz=")]
    require(tick in ([], ["nohz=off"]), "unexpected one-shot guest tick setting")
    tap = field(trial, "timers.tap")
    stress_flags = [arg for arg in cmdline if arg.startswith(("lab.shots=", "lab.stress="))]
    valid = tap.startswith("Setting timers for every 1 seconds\n") and "[UNSUPPORTED]" not in tap
    if profile is None and stress_flags == ["lab.shots=only"]:
        require(valid and "PERIODIC" not in tap, "unexpected periodic workload in one-shot-only run")
    elif profile is None:
        require(valid and tap.count("PERIODIC max latency:") == 12 and not stress_flags,
                "expected a full one-second set-timer-lat run")
    else:
        require(valid and "PERIODIC" not in tap and stress_flags == ["lab.shots=only", f"lab.stress={profile}"],
                "unexpected stress profile or timer selection")
    require(field(trial, "test-exit.txt") == ("1" if "[FAILED]" in tap else "0"),
            "incorrect set-timer-lat exit")
    shots = reader["read_shots"](tap)
    protocol = reader["oneshot_markers"]
    groups = protocol.read_markers(trial, len(shots))
    host = clocks["HostClocks"](trial)
    check_clocks(host, [m for g in groups for m in g])
    rows = [_case(shot, group, host, protocol)
            for shot, group in zip(shots, groups, strict=True)]
    delays = [row["observed_ns"] for row in rows]
    failed = [row for row in rows if row["verdict"] == "FAILED"]
    return dict(kernel=kernel, probe=probe[0], setting="periodic" if tick else "default",
                cases=len(rows), failed=len(failed), median_ns=median(delays), maximum_ns=max(delays),
                marker_agreement=sum(r["external"] == "corroborated" for r in rows),
                externally_corroborated=sum(r["external"] == "corroborated" for r in failed),
                median_host_rate=round(median(r["host_mono_ms_per_raw_s"] for r in rows), 3),
                sampled_tick_us=sorted({v for r in rows for v in r["sampled_tick_us"]}), rows=rows)
