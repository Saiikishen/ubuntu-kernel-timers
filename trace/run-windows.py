"""Check, prepare or run a timer experiment from Windows through Ubuntu WSL."""

import argparse
from pathlib import Path
import socket
import subprocess
import sys


PROJECT = Path(__file__).resolve().parents[1]


def run(args):
    wsl = ["wsl.exe"]
    if args.distro:
        wsl += ["-d", args.distro]
    account = ["-u", args.linux_user] if args.linux_user else []
    # Ask WSL to resolve the default or requested account, including its home.
    user = subprocess.check_output(
        [*wsl, *account, "--exec", "id", "-un"], cwd=PROJECT, timeout=45
    ).decode("utf-8", errors="replace").strip()
    if not user or user == "root" or "\n" in user:
        raise ValueError("Select a non-root WSL account with --linux-user.")
    root = [*wsl, "-u", "root", "--exec", "env"]
    if args.lab_dir:
        root.append("LAB_DIR=" + args.lab_dir)
    if args.qemu_bin:
        root.append("QEMU_BIN=" + args.qemu_bin)
    if args.custom_kernel:
        root.append("CUSTOM_KERNEL=" + args.custom_kernel)
    launcher = ["bash", "trace/frozen-bash.sh"]
    if args.kind in ("doctor", "prepare"):
        check = [*root, *launcher, "trace/live-lab.sh", args.kind, user]
        if args.require_pair:
            check.append("--require-pair")
        subprocess.run(check,
                       cwd=PROJECT, check=True, timeout=60 if args.kind == "doctor" else 900)
        return

    out = args.output.resolve()
    if not out.is_relative_to(PROJECT) or out == PROJECT:
        raise ValueError("Use a new trial directory inside the project.")
    if out.exists():
        raise ValueError(f"Trial output already exists: {out}")
    relative = out.relative_to(PROJECT).as_posix()
    unprivileged = [*root, "/usr/sbin/runuser", "-u", user, "-G", "kvm", "--"]
    if args.kind in ("baseline", "custom"):
        env = ["env", "ACCEL=kvm"]
        if args.clock == "hpet":
            env.append("GUEST_CLOCKSOURCE=hpet")
        subprocess.run([*unprivileged, *env, *launcher, "scripts/boot.sh", args.kind, relative],
                       cwd=PROJECT, check=True, timeout=3660)
        return

    out.mkdir(parents=True, exist_ok=False)
    with socket.socket() as port_probe:
        port_probe.bind(("127.0.0.1", 0))
        port = str(port_probe.getsockname()[1])
    timeout = 360 if args.kind.startswith("nsleep") else 180
    receiver = [sys.executable, "-B", "trace/host-clock.py", "--connect",
                "127.0.0.1:" + port, "--samples", "15" if args.kind in ("markers", "witness") else "5", "--timeout", str(timeout),
                "--output", str(out / "host-clock.tsv")]
    if args.kind.startswith("nsleep"):
        receiver.append("--nsleep")
    trial = [args.clock, relative, port, args.kind]
    if args.kind.startswith(("delivery", "nsleep")):
        vm = [*root, *launcher, "trace/boot-delivery.sh", user, *trial]
        if args.periodic_tick:
            vm.append("periodic")
    else:
        vm = [*unprivileged, *launcher, "trace/boot.sh", *trial]
    with (out / "collector.log").open("w") as log, subprocess.Popen(
        receiver, cwd=PROJECT, stdout=log, stderr=subprocess.STDOUT
    ) as collector:
        try:
            subprocess.run(vm, cwd=PROJECT, check=True, timeout=timeout + 30)
            status = collector.wait(timeout=15)
            if status:
                sys.exit(f"Windows clock capture failed; see {out/'collector.log'}")
        finally:
            if collector.poll() is None:
                collector.terminate()
    print(f"Collected {args.clock} trace in {relative}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clock", choices=["kvm-clock", "hpet"])
    parser.add_argument("output", type=Path, help="new trial directory inside this project")
    parser.add_argument("--distro", help="WSL distribution (default: current WSL default)")
    parser.add_argument("--linux-user", help="non-root account (default: distribution default)")
    parser.add_argument("--lab-dir", help="absolute path of the prepared Linux lab")
    parser.add_argument("--qemu-bin", help="absolute Linux path to qemu-system-x86_64")
    parser.add_argument("--custom-kernel", help="absolute Linux path to the comparison kernel image")
    parser.add_argument("--require-pair", action="store_true",
                        help="also check the custom kernel and uninstrumented guest for a comparison")
    parser.add_argument("--kind", choices=["doctor", "prepare", "baseline", "custom", "markers",
                        "witness", "upstream", "delivery", "delivery-program", "nsleep", "nsleep-lite"], default="markers")
    parser.add_argument("--periodic-tick", action="store_true",
                        help="use nohz=off in an nsleep-lite control guest")
    args = parser.parse_args()
    if args.periodic_tick and args.kind != "nsleep-lite":
        parser.error("--periodic-tick requires --kind nsleep-lite")
    if args.require_pair and args.kind not in ("doctor", "prepare"):
        parser.error("--require-pair is for doctor or prepare")
    if args.custom_kernel is not None:
        if args.kind != "custom" and not args.require_pair:
            parser.error("--custom-kernel requires --kind custom or --require-pair")
        if not args.custom_kernel.startswith("/"):
            parser.error("--custom-kernel requires an absolute Linux path")
    if any(path and not path.startswith("/") for path in (args.lab_dir, args.qemu_bin)):
        parser.error("--lab-dir and --qemu-bin require absolute Linux paths")
    if sys.platform != "win32":
        parser.error("run this launcher with Windows Python on a WSL2 host")
    try:
        run(args)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Live {args.kind} failed: {error}\n")


if __name__ == "__main__":
    main()
