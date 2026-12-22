"""Compare top-level program results emitted by the installed timers collection."""

import argparse
from collections import Counter
from pathlib import Path
import re


RESULT = re.compile(
    r"^(ok|not ok)\s+(\d+)\s+(?:-\s+)?selftests:\s+timers:\s+(\S+)"
    r"(?:\s+#\s*(.*?))?\s*$"
)


def field(directory, name):
    return (directory / name).read_text(encoding="utf-8").strip()


def host_manifest(directory, variant):
    manifest = {}
    for line in field(directory, "host-manifest.txt").splitlines():
        key, separator, value = line.partition("=")
        if not separator or key in manifest or not value.strip():
            raise ValueError(f"{directory}: invalid host manifest line {line!r}")
        manifest[key] = value.strip()
    for key in ("qemu_version", "settings", "variant"):
        if key not in manifest:
            raise ValueError(f"{directory}: host manifest missing {key}")
    for key in ("qemu_sha256", "initramfs_sha256", "kernel_sha256"):
        if not re.fullmatch(r"[0-9a-f]{64}", manifest.get(key, "")):
            raise ValueError(f"{directory}: invalid or missing {key}")
    if manifest["variant"] != variant:
        raise ValueError(f"{directory}: expected {variant} run; found {manifest['variant']}")
    if not (directory / "runner-exit.txt").is_file():
        raise ValueError(f"{directory}: missing completed guest run; check serial.log for boot errors")
    return manifest


def collect(directory):
    expected = field(directory, "test-list.txt").splitlines()
    plan = []
    results = {}
    numbers = set()
    with (directory / "timers.tap").open(encoding="utf-8", errors="replace") as log:
        for line in log:
            # kselftest prefixes the nested output from each binary with '# '.
            if line.startswith("Bail out!"):
                raise ValueError(f"{directory}: test runner bailed out")
            if match := re.fullmatch(r"1\.\.(\d+)\s*", line):
                plan.append(int(match[1]))
            match = RESULT.match(line)
            if not match:
                continue
            outcome, number, name, directive = match.groups()
            number = int(number)
            if number in numbers or name in results:
                raise ValueError(f"{directory}: duplicate TAP result for {name} / {number}")
            numbers.add(number)
            first_word = (directive or "").split()[:1]
            if first_word and first_word[0].upper() in {"SKIP", "XFAIL", "TIMEOUT"}:
                status = first_word[0].upper()
            else:
                status = "PASS" if outcome == "ok" else "FAIL"
            results[name] = status
    if (not expected or plan != [len(expected)] or set(expected) != results.keys()
            or numbers != set(range(1, len(expected) + 1))):
        missing = sorted(set(expected) - results.keys())
        raise ValueError(
            f"{directory}: incomplete or inconsistent TAP output "
            f"(plan {plan}, expected {len(expected)}, received {len(results)}, missing {missing})"
        )
    return results


def read_pair(baseline, custom):
    """Validate paired guests before interpreting their top-level TAP results."""
    stock_host = host_manifest(baseline, "baseline")
    custom_host = host_manifest(custom, "custom")
    for key in ("qemu_version", "qemu_sha256", "initramfs_sha256", "settings"):
        if stock_host[key] != custom_host[key]:
            raise ValueError(f"QEMU host manifests differ in {key}")
    if stock_host["kernel_sha256"] == custom_host["kernel_sha256"]:
        raise ValueError("Both boots used the same kernel image")
    if field(baseline, "kernel-cmdline.txt") != field(custom, "kernel-cmdline.txt"):
        raise ValueError("Effective guest kernel command lines differ")
    for filename in ["test-files.sha256", "selftest-source.txt", "test-list.txt"]:
        if field(baseline, filename) != field(custom, filename):
            raise ValueError(f"{filename} differs; use the same installed tests for both runs")
    if field(baseline, "boot-id.txt") == field(custom, "boot-id.txt"):
        raise ValueError("Both captures came from the same guest boot")
    releases = [field(directory, "kernel-release.txt") for directory in (baseline, custom)]
    if releases[0] == releases[1] and (
        field(baseline, "kernel-version.txt") == field(custom, "kernel-version.txt")
    ):
        raise ValueError("Kernel release and build identity are identical in both runs")

    return stock_host, custom_host, releases, collect(baseline), collect(custom)


def compare(baseline, custom):
    stock_host, custom_host, releases, before, after = read_pair(baseline, custom)
    lines = ["# Ubuntu kernel timers selftests", "", "| Guest | Kernel | Clocksource | Runner exit |",
             "|---|---|---|---:|"]
    for label, directory, release in zip(["Baseline", "Custom"], [baseline, custom], releases):
        clock = field(directory, "clocksource.txt")
        runner_exit = field(directory, "runner-exit.txt")
        lines.append(f"| {label} | `{release}` | `{clock}` | {runner_exit} |")
    source = field(baseline, "selftest-source.txt")
    lines.extend(["", f"Both runs used the same installed timers collection from `{source}`.",
                  "", f"Both guests ran on `{stock_host['qemu_version']}`.",
                  "", "Both boots used the following QEMU settings.", "", "```sh", stock_host["settings"], "```",
                  "", "| Input | SHA-256 |", "|---|---|",
                  f"| QEMU executable | `{stock_host['qemu_sha256']}` |",
                  f"| Ubuntu guest initramfs | `{stock_host['initramfs_sha256']}` |",
                  f"| Baseline kernel image | `{stock_host['kernel_sha256']}` |",
                  f"| Custom kernel image | `{custom_host['kernel_sha256']}` |", "",
                  "| Program outcome | Baseline | Custom |", "|---|---:|---:|"])
    old_counts, new_counts = Counter(before.values()), Counter(after.values())
    for status in ("PASS", "FAIL", "SKIP", "TIMEOUT", "XFAIL"):
        lines.append(f"| {status} | {old_counts[status]} | {new_counts[status]} |")
    changes = sum(before[name] != after[name] for name in before)
    lines.extend(["", f"{changes} of {len(before)} test programs changed outcome.", "",
                  "| Test program | Baseline | Custom |", "|---|---|---|"])
    for name, status in before.items():
        lines.append(f"| `{name}` | {status} | {after[name]} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("custom", type=Path)
    args = parser.parse_args()
    try:
        print(compare(args.baseline, args.custom))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Comparison failed: {exc}\n")


if __name__ == "__main__":
    main()
