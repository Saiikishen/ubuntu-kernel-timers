"""Coordinate a Windows QPC receiver, WSL observers and the isolated guest."""
from contextlib import contextmanager
from pathlib import Path
import shutil
import subprocess
import sys
import time

from . import ROOT


def wsl(args):
    if sys.platform != "win32" or not shutil.which("wsl.exe"):
        raise RuntimeError("Live capture needs Windows Python and WSL2. Use 'replay' on this system.")
    distro = ["-d", args.distro] if args.distro else []
    return ["wsl.exe", *distro, "-u", "root", "--exec"]


def launcher(args, kind, target):
    options = []
    if kind == "doctor" and args.compare:
        options.append("--require-pair")
    if kind in ("doctor", "custom") and args.custom_kernel:
        options.extend(["--custom-kernel", args.custom_kernel])
    for name in ("distro", "linux_user", "lab_dir", "qemu_bin"):
        value = getattr(args, name)
        if value:
            options.extend(["--" + name.replace("_", "-"), value])
    command = [sys.executable, "-B", "trace/run-windows.py", "kvm-clock",
               str(target), "--kind", kind, *options]
    result = subprocess.run(command, cwd=ROOT)
    if result.returncode:
        raise RuntimeError(f"Live {kind} failed. Check the diagnostic above and any logs under {target}.")


def preflight(args):
    prefix = wsl(args)
    launcher(args, "doctor", ".")
    if args.minimal:
        return False
    check = """from pathlib import Path
import os, sys
required = ['/dev/ptp_hyperv', '/sys/kernel/tracing/kprobe_events']
missing = [p for p in required if not Path(p).exists()]
if missing:
    sys.exit("Missing " + ", ".join(missing))
if not os.access(required[1], os.W_OK):
    sys.exit("The kernel probe registry is read-only")
"""
    if subprocess.run([*prefix, "python3", "-c", check], cwd=ROOT, timeout=30).returncode:
        raise RuntimeError("Host clock diagnostics unavailable. Use 'run --minimal' for guest and KVM tracing.")
    active = subprocess.run([*prefix, "systemctl", "is-active", "--quiet", "systemd-timesyncd"],
                            cwd=ROOT, stderr=subprocess.DEVNULL, timeout=20).returncode == 0
    print("Clock capture includes Hyper-V and Windows. Ubuntu NTP polling " +
          ("enabled." if active else "skipped (timesyncd inactive)."), flush=True)
    return active


@contextmanager
def monitors(args, out, ntp):
    """Stop observers cooperatively so the kernels can release private trace instances."""
    if args.minimal:
        yield
        return
    linux = [*wsl(args), "python3", "-B"]
    win = [sys.executable, "-B"]
    stop = out / "stop"
    clocks = out / "clocks"
    clocks.mkdir()
    observers = [
        ("tick-writer", linux, out / "discipline", "samples.tsv"),
        ("offset-steps", linux, clocks / "step-events", "host.txt"),
        ("offset-sample", linux, clocks / "direct", "samples.tsv"),
        ("windows-offset", win, clocks / "windows", "samples.tsv"),
    ]
    if ntp:
        observers.append(("offset-ntp", linux, clocks / "ntp", "packets.tsv"))
    jobs = {}
    try:
        for name, interpreter, folder, ready in observers:
            cmd = [*interpreter, f"trace/{name}.py", folder.relative_to(ROOT).as_posix(),
                   "--seconds", "480", "--stop-file", stop.relative_to(ROOT).as_posix()]
            if name == "windows-offset":
                cmd.extend(["--distro", args.distro or ""])
            log = out / (name + ".log")
            with log.open("xb") as stream:
                proc = subprocess.Popen(cmd, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
            jobs[log] = proc, folder / ready
        deadline = time.monotonic() + 30
        for log, (proc, ready) in jobs.items():
            while not ready.exists() or not ready.stat().st_size:
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(f"Observer failed to start. See {log} or retry with --minimal.")
                time.sleep(.1)
        yield
        for log, (proc, _) in jobs.items():
            if proc.poll() is not None:
                raise RuntimeError(f"Observer stopped before the guest. See {log}")
    finally:
        stop.touch()
        errors = []
        for log, (proc, _) in jobs.items():
            try:
                if proc.wait(timeout=20):
                    errors.append(log.name)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                errors.append(log.name)
        if errors and sys.exc_info()[0] is None:
            raise RuntimeError("Observer collection failed. Inspect " + ", ".join(errors))


def capture(args, out):
    ntp = preflight(args)
    launcher(args, "prepare", ".")
    if args.compare:
        for kernel in ("baseline", "custom"):
            launcher(args, kernel, out / kernel)
    print("Capturing the stock kernel's nsleep-lat test. Allow several minutes.", flush=True)
    with monitors(args, out, ntp):
        launcher(args, "nsleep", out / "guest")
