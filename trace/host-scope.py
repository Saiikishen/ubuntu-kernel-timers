"""Retain lab timer object expiries and remove unrelated task identities."""
import argparse
import gzip
import re


LINE = re.compile(r"^\s*(.*)-(\d+)(\s+\[\d+\]\s+\S+\s+\d+\.\d+:\s+(\w+):\s*)(.*)$")
TOKEN = re.compile(r"\bhrtimer=([0-9a-fA-F]+)\b")
SWITCH_TASK = re.compile(r"(prev|next)_comm=(.*?) \1_pid=(\d+)")
OTHER = "2147483647"


def collect(input_name, output_name, tids, vcpu_event):
    timers = set()
    seen = set()
    count = 0
    with open(input_name, encoding="utf-8", errors="replace") as source, \
            gzip.open(output_name, "xt", encoding="utf-8", compresslevel=2) as target:
        for line in source:
            if line.startswith("#"):
                target.write(line)
                continue
            if "LOST" in line and "EVENTS" in line:
                raise ValueError("ftrace reported dropped events")
            match = LINE.match(line)
            if not match:
                if line.strip():
                    raise ValueError(f"unrecognized ftrace line near record {count}")
                continue
            comm, tid, context, event, detail = match.groups()
            seen.add((event, tid))
            if event.startswith("hrtimer_"):
                obj = TOKEN.search(detail)
                key = obj.group(1) if obj else None
                if event == "hrtimer_start" and tid in tids and key:
                    timers.add(key)
                if event == "hrtimer_expire_entry" and key not in timers:
                    continue
                detail = re.sub(r"\bfunction=(?:0x)?[0-9a-fA-F]{12,16}\b",
                                "function=unresolved_kvm_callback", detail)
            if tid not in tids and tid != "0":
                comm, tid = "other", OTHER
            if event == "sched_switch":
                def redact(other):
                    side, name, task = other.groups()
                    if task not in tids and task != "0":
                        name, task = "other", OTHER
                    return f"{side}_comm={name} {side}_pid={task}"
                detail = SWITCH_TASK.sub(redact, detail)
            target.write(f"{comm:>16}-{tid}{context}{detail}\n")
            count += 1
    if not count:
        raise ValueError("empty host trace")
    if not all((vcpu_event, tid) in seen for tid in tids) or not any(
            ("kvm_pio", tid) in seen for tid in tids):
        raise ValueError("missing lab vCPU KVM entries or guest PIO markers")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace")
    parser.add_argument("archive")
    parser.add_argument("tids", nargs="+")
    parser.add_argument("--vcpu-event", choices=("kvm_entry", "kvm_hv_timer_state"), default="kvm_entry")
    args = parser.parse_args()
    collect(args.trace, args.archive, set(args.tids), args.vcpu_event)
