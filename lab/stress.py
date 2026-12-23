"""Interleave idle controls and guest-local loads on one Linux/KVM host."""
import json
import re
import shutil
import subprocess

from . import ROOT, linux_host, linux_report, linux_shot, stress_html, stress_summary
from .linux_report import _text

PLAN = "stress-plan.json"
PROFILES = ("cpu", "memory", "io")


def from_windows(args, out):
    """Run the Linux command under the WSL login with temporary KVM access."""
    if not args.allow_wsl:
        raise ValueError("Add --allow-wsl to record a labelled WSL stress control from Windows.")
    if not args.check and out.exists():
        raise ValueError(f"Choose a new output directory. {out} already exists.")
    wsl = ["wsl.exe", *(["-d", args.distro] if args.distro else [])]
    user = subprocess.check_output([*wsl, "--exec", "id", "-un"], cwd=ROOT, timeout=45,
                                   encoding="utf-8").strip()
    if not user or user == "root" or "\n" in user:
        raise ValueError("Select a WSL distribution with a non-root default user.")
    command = [*wsl, "-u", "root", "--exec", "/usr/sbin/runuser", "-u", user, "-G", "kvm", "--",
               "/usr/bin/python3", "-B", "timerlab.py", "stress", "--allow-wsl",
               "--profiles", *args.profiles, "--repeat", str(args.repeat)]
    for flag in ("compare", "periodic", "fail_on_test", "check"):
        if getattr(args, flag):
            command.append("--" + flag.replace("_", "-"))
    for key in ("lab_dir", "custom_kernel", "qemu_bin", "machine"):
        value = getattr(args, key)
        if value:
            command.append("--" + key.replace("_", "-") + "=" + value)
    if not args.check:
        command.append("--output=" + out.relative_to(ROOT).as_posix())
        print(f"Windows output: {out}", flush=True)
    result = subprocess.run(command, cwd=ROOT)
    if result.returncode == 0 or result.returncode == 130:
        return result.returncode
    # WSL itself can exit 1 before Python starts. Only propagate a test
    # failure for a completed capture with a corresponding failing verdict.
    if result.returncode == 1 and args.fail_on_test and (out / "report.json").is_file():
        if json.loads(_text(out, "report.json")).get("status") == "FAIL":
            return 1
    return 2


def orders(profiles, repeats):
    """Balance position by rotation, with each predecessor once in a four-round block."""
    n = len(profiles)
    pattern = [0, 1, 3, 2] if n == 4 else list(range(n))
    return [[profiles[(i + r) % n] for i in pattern] for r in range(repeats)]


def capture(args, out):
    plan, env = linux_host.preflight(args, stress=True)
    plan["profiles"] = ["idle", *args.profiles]
    plan["orders"] = orders(plan["profiles"], plan["repeats"])
    (out / PLAN).write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    for profile in plan["profiles"]:
        (out / profile).mkdir()
    for n, order in enumerate(plan["orders"], 1):
        for profile in order:
            linux_host._batch(out / profile, plan, env, "oneshot", n, profile=profile)
    (out / linux_report.DONE).write_text(plan["host"]["boot_id"] + "\n", encoding="utf-8")


def _plan(source):
    plan = linux_report.read_plan(source, PLAN)
    profiles = plan.get("profiles")
    if (plan["workloads"] != ["oneshot"] or not isinstance(profiles, list) or len(profiles) < 2
            or profiles[0] != "idle" or not all(p in PROFILES for p in profiles[1:])
            or len(set(profiles)) != len(profiles)
            or plan.get("orders") != orders(profiles, plan["repeats"])):
        raise ValueError("Invalid stress profiles or run order")
    if {d.name for d in source.iterdir() if d.is_dir()} != set(profiles):
        raise ValueError("Stress directories do not match the plan")
    for profile in profiles:
        linux_report.check_folders(source / profile, plan)
    return plan


def import_capture(source, out):
    plan = _plan(source)
    for name in (PLAN, linux_report.DONE):
        shutil.copyfile(source / name, out / name)
    for profile in plan["profiles"]:
        shutil.copytree(source / profile, out / profile, ignore=shutil.ignore_patterns(
            "boot.log", "sampler.log", "pidfile-location.txt", "report.*"))


def _load(folder, profile):
    """Confirm that two warmed workers covered the entire guest test."""
    window = _text(folder, "stress-window.txt").split()
    if (len(window) != 3 or window[0] != profile
            or any(not re.fullmatch(r"\d+\.\d{2}", v) for v in window[1:])):
        raise ValueError(f"Invalid stress window in {folder}")
    # /proc/uptime truncates to centiseconds. These guests never suspend.
    start, end = (int(v.replace(".", "")) * 10_000_000 for v in window[1:])
    # The pinned selftest watches each of 12 one-shot timers for five seconds.
    if end - start < 60_000_000_000 - 10_000_000:
        raise ValueError("Short timer window")
    if profile == "idle":
        if (folder / "stress-work.txt").exists():
            raise ValueError("Idle guest recorded unexpected work")
        return None
    load = {}
    for line in _text(folder, "stress-work.txt").splitlines():
        key, value = line.split("=", 1)
        if key in load:
            raise ValueError("Duplicate worker field")
        load[key] = value if key == "profile" else int(value)
    keys = {"profile", "workers", "start_ns", "ready_ns", "stop_ns", "work0", "work1", "cpu_ns"}
    unit = {"cpu": 65536, "memory": 96 << 20, "io": 16 << 20}[profile]
    if (load.keys() != keys or load["profile"] != profile or load["workers"] != 2
            or not 0 < load["start_ns"] <= load["ready_ns"] <= start < end <= load["stop_ns"]
            or load["work0"] % unit or load["work1"] % unit
            or min(load["work0"], load["work1"], load["cpu_ns"]) <= 0):
        raise ValueError(f"Incomplete worker activity or coverage in {folder}")
    load["cpu_seconds_per_second"] = load["cpu_ns"] / (load["stop_ns"] - load["ready_ns"])
    return load


def _interrupts(folder, filename):
    lines = _text(folder, filename).splitlines()
    counts, = [line.split()[1:3] for line in lines if line.lstrip().startswith("LOC:")]
    first, second = map(int, counts)
    return first + second


def _trial(source, plan, n, profile, variant, seen, common):
    directory = f"{profile}/{n:02}-oneshot-{variant}"
    folder = source / directory
    boot = _text(folder, "boot-id.txt")
    if not boot or boot in seen or _text(folder, "host-boot-id.txt") != plan["host"]["boot_id"]:
        raise ValueError(f"Repeated or mismatched boot in {directory}")
    seen.add(boot)
    inputs = linux_report._inputs(folder, "oneshot")
    worker = _text(folder, "stress-worker.sha256")
    if not re.fullmatch(r"[0-9a-f]{64}  /opt/lab/stress-worker", worker):
        raise ValueError(f"Invalid stress worker in {directory}")
    inputs["worker_sha256"] = worker.split()[0]
    tag = f"lab.stress={profile}"
    settings = inputs["settings"]
    if (inputs["variant"] != variant or not settings.startswith(f" -machine {plan['machine']} -accel kvm ")
            or not settings.endswith(tag) or settings.count("lab.stress=") != 1):
        raise ValueError(f"Incorrect guest settings in {directory}")
    m = linux_shot.analyze(folder, profile=profile)
    if m["setting"] != plan["setting"]:
        raise ValueError(f"Incorrect idle tick setting in {directory}")
    # Only the kernel image and the requested stress profile may vary.
    identities = {k: inputs[k] for k in ("qemu_sha256", "shim_sha256", "image_sha256", "worker_sha256")}
    identities.update({"kernel-" + variant: inputs["kernel_sha256"], "release-" + variant: m["kernel"],
                       "probe": m["probe"], "source": _text(folder, "selftest-source.txt"),
                       "settings": settings.removesuffix(tag),
                       "cmdline": _text(folder, "kernel-cmdline.txt").replace(tag, "")})
    for key, value in identities.items():
        if not value or common.setdefault(key, value) != value:
            raise ValueError(f"Inconsistent {key} in {directory}")
    local = _interrupts(folder, "interrupts-after.txt") - _interrupts(folder, "interrupts-before.txt")
    if local < 0:
        raise ValueError(f"Invalid local interrupt counters in {directory}")
    return dict(round=n, profile=profile, variant=variant, directory=directory, boot_id=boot,
                inputs=inputs, measurement=m, load=_load(folder, profile), local_interrupts=local)


def analyze(out):
    plan = _plan(out)
    trials, seen, common = [], set(), {}
    previous = 0
    for n, order in enumerate(plan["orders"], 1):
        for profile in order:
            batch = [_trial(out, plan, n, profile, variant, seen, common) for variant in plan["variants"]]
            waits = [t["measurement"]["rows"] for t in batch]
            if min(rows[0]["start_raw_ns"] for rows in waits) <= previous:
                raise ValueError("Stress measurements do not follow the recorded run order")
            previous = max(rows[-1]["end_raw_ns"] for rows in waits)
            trials.extend(batch)
    if common["kernel-baseline"] == common.get("kernel-custom"):
        raise ValueError("The comparison must use different kernel images")
    report = stress_summary.summarize(plan, trials)
    (out / "report.html").write_text(stress_html.render(report), encoding="utf-8")
    (out / "report.md").write_text(stress_summary.markdown(report), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
