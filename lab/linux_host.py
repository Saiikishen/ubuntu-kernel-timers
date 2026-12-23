"""Unprivileged Linux/KVM capture. No Windows receiver, tracefs or clock writes."""
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys
import time

from . import ROOT, VERSION

MACHINE = "pc-i440fx-10.0"
BOOT = Path("/proc/sys/kernel/random/boot_id")
CLOCK = Path("/sys/devices/system/clocksource/clocksource0/current_clocksource")
IMAGES = {"oneshot": "guest-oneshot.cpio.gz", "nsleep": "guest-nsleep-lite.cpio.gz"}


def classify(release, version, environment, hypervisor, detector):
    if ("microsoft" in (release + version).lower() or "wsl" in release.lower()
            or environment or detector == "wsl"):
        return "wsl"
    if hypervisor or detector not in ("none", "unavailable"):
        return "virtualized-linux"
    return "linux-no-virtualization-detected"


def identity():
    release = platform.release()
    detector = "unavailable"
    if shutil.which("systemd-detect-virt"):
        result = subprocess.run(["systemd-detect-virt"], capture_output=True, text=True, timeout=5)
        detector = result.stdout.strip() or detector
    cpu = Path("/proc/cpuinfo").read_text().split("\n\n", 1)[0]
    hypervisor = "hypervisor" in cpu.split()
    wsl = (any(os.environ.get(k) for k in ("WSL_INTEROP", "WSL_DISTRO_NAME"))
           or Path("/proc/sys/fs/binfmt_misc/WSLInterop").exists())
    kind = classify(release, Path("/proc/version").read_text(), wsl, hypervisor, detector)
    return dict(kind=kind, release=release, hypervisor=hypervisor, detector=detector,
                boot_id=BOOT.read_text().strip(), clocksource=CLOCK.read_text().strip(),
                cpu=next((s.split(":", 1)[1].strip() for s in cpu.splitlines()
                          if s.startswith("model name")), "unknown"))


def _file(path):
    if not path.is_file() or not path.stat().st_size or not os.access(path, os.R_OK):
        raise ValueError(f"Missing or unreadable {path}. See LINUX.md for guest preparation.")


def preflight(args, *, stress=False):
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise ValueError("Run the Linux backend from x86-64 Linux with /dev/kvm. See LINUX.md.")
    if os.geteuid() == 0:
        raise ValueError("Run QEMU as an ordinary user with access to the kvm group.")
    host = identity()
    if host["kind"] == "wsl" and not args.allow_wsl:
        raise ValueError("WSL detected. Use --allow-wsl for a labeled control or use a Linux host outside WSL.")
    print(f"Linux host {host['release']} ({host['kind']}), clocksource {host['clocksource']}", flush=True)
    import fcntl
    try:
        with open("/dev/kvm", "rb+", buffering=0) as kvm:
            if fcntl.ioctl(kvm, 0xAE00, 0) != 12:  # KVM_GET_API_VERSION
                raise ValueError("Incompatible /dev/kvm API")
    except OSError as exc:
        raise ValueError(f"Cannot use /dev/kvm. Check hardware virtualization and kvm group access. {exc}") from exc
    lab = Path(args.lab_dir or os.getenv("LAB_DIR") or Path.home() / "ubuntu-kernel-timers-lab").resolve()
    binary = args.qemu_bin or os.getenv("QEMU_BIN")
    local = Path.home() / "qemu-dev/build/qemu-system-x86_64"
    if not binary:
        binary = local if os.access(local, os.X_OK) else shutil.which("qemu-system-x86_64")
    if not binary or not os.access(binary, os.X_OK):
        raise ValueError("Set --qemu-bin to an executable qemu-system-x86_64")
    binary = str(Path(binary).resolve())
    for tool in ("bash", "timeout", "python3", "sha256sum", "mktemp"):
        if not shutil.which(tool):
            raise ValueError("Missing Linux command " + tool)

    def options(flag):
        return subprocess.check_output([binary, flag, "help"], timeout=15, text=True).splitlines()

    if "kvm" not in (line.strip() for line in options("-accel")):
        raise ValueError("QEMU lacks KVM acceleration")
    machines = {line.split()[0] for line in options("-machine") if line.strip()}
    machine = args.machine or (MACHINE if MACHINE in machines else "pc")
    if machine not in machines:
        raise ValueError("Unsupported QEMU machine " + machine)
    workloads = list(IMAGES) if args.workload == "both" else [args.workload]
    if stress:
        _file(lab / "trace/guest-stress.cpio.gz")
    else:
        for name in workloads:
            _file(lab / "trace" / IMAGES[name])
    _file(lab / "trace/qemu-stamp.so")
    _file(lab / "baseline/vmlinuz")
    env = dict(os.environ, LAB_DIR=str(lab), QEMU_BIN=binary, TIMERLAB_MACHINE=machine,
               TIMERLAB_LINUX_CAPTURE="1")
    if args.compare:
        old = lab / "kbuild/arch/x86/boot/bzImage"
        custom = Path(args.custom_kernel or os.getenv("CUSTOM_KERNEL") or
                      (old if old.is_file() else Path.home() / "ubuntu-kernel-build-output/bzImage")).resolve()
        _file(custom)
        if custom.samefile(lab / "baseline/vmlinuz"):
            raise ValueError("The two kernel paths refer to the same file")
        env["CUSTOM_KERNEL"] = str(custom)
    plan = dict(version=VERSION, host=host, machine=machine, workloads=workloads,
                variants=["baseline", "custom"] if args.compare else ["baseline"],
                setting="periodic" if args.periodic else "default", repeats=args.repeat)
    tests = ", ".join(f"{w} ({' + '.join(variants_for(plan, w))})" for w in workloads)
    print(f"KVM ready. {machine}. {tests}", flush=True)
    if stress:
        print(f"Guest load: idle, {', '.join(args.profiles)}. {args.repeat} round(s).", flush=True)
    return plan, env


def variants_for(plan, workload):
    # Port E9 needs ioperm, disabled on the project's custom image. Keep
    # nsleep identical to the single stock VM in the historical controls.
    return plan["variants"] if workload == "oneshot" else ["baseline"]


def _stop(process):
    if process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=5)
        except ProcessLookupError:
            pass
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.wait()


def _batch(out, plan, env, workload, repeat, *, profile=None):
    jobs = []

    def start(command, folder, name):
        with (folder / (name + ".log")).open("xb") as log:
            p = subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        jobs.append((p, folder, name))
        return p

    variants = variants_for(plan, workload)
    setting = plan["setting"]
    print(f"Round {repeat}, {profile or workload}, {setting}. Starting {len(variants)} guest(s).", flush=True)
    # Start the pair together, reversing launch order between repetitions.
    try:
        for variant in (variants if repeat % 2 else reversed(variants)):
            folder = out / f"{repeat:02}-{workload}-{variant}"
            folder.mkdir()
            (folder / "host-boot-id.txt").write_text(BOOT.read_text())
            if profile is not None:
                cmd = ["bash", "trace/oneshot-vm.sh", variant, str(folder), "stress", profile, setting]
            elif workload == "oneshot":
                cmd = ["bash", "trace/oneshot-vm.sh", variant, str(folder),
                       "periodic" if setting == "periodic" else "plain"]
            else:
                cmd = ["bash", "trace/boot.sh", "kvm-clock", str(folder), "local", "nsleep-lite", setting]
            guest = start(cmd, folder, "boot")
            start([sys.executable, "-B", "trace/host-clock-pairs.py", str(guest.pid),
                   str(folder / "host-clock-pairs.tsv"), "--interval", "0.01"], folder, "sampler")
        deadline = time.monotonic() + 460
        while jobs:
            for job in jobs[:]:
                p, folder, name = job
                if p.poll() is None:
                    continue
                if p.returncode:
                    raise RuntimeError(f"{name} failed in {folder}. Inspect {name}.log and serial.log.")
                if name == "boot":
                    print(f"Collected {folder.name}", flush=True)
                jobs.remove(job)
            if time.monotonic() > deadline:
                raise RuntimeError(f"Timed out waiting for {workload} and its host clock sampler")
            if jobs:
                time.sleep(.1)
    finally:
        for p, _, _ in reversed(jobs):
            _stop(p)
    if BOOT.read_text().strip() != plan["host"]["boot_id"] or CLOCK.read_text().strip() != plan["host"]["clocksource"]:
        raise ValueError("Host boot or clocksource changed during the experiment")


def capture(args, out):
    plan, env = preflight(args)
    (out / "linux-host.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    for repeat in range(1, plan["repeats"] + 1):
        for workload in plan["workloads"]:
            _batch(out, plan, env, workload, repeat)
    (out / "capture-complete.txt").write_text(plan["host"]["boot_id"] + "\n")
