"""Match one-shot UART markers, retaining the legacy outer-only format."""
from analyze import BOUND, SECOND, require, tsv


def read_markers(trial, count):
    """Every trial must have exactly one complete, consistent wire format."""
    raw = tsv(trial / "qemu-raw.tsv")
    symbols = "".join(r["marker"] for r in raw)
    require(len(symbols) == len(raw) and all(len(m["marker"]) == 1 for m in raw)
            and symbols in ("P" + "SE" * count + "D", "P" + "SseE" * count + "D"),
            "guest/host one-shot marker sequence does not match")
    require((trial / "port.bin").read_bytes() == symbols.encode("ascii"), "QEMU port bytes differ")
    require(all(0 <= int(r["before_ns"]) <= int(r["after_ns"]) for r in raw) and
            all(int(a["after_ns"]) <= int(b["before_ns"]) for a, b in zip(raw, raw[1:])),
            "host marker timestamp order differs")
    width = 4 if "s" in symbols else 2
    return [raw[i:i+width] for i in range(1, len(raw)-1, width)]


def bounds(group):
    # S, guest start, s, arm, handler, e, guest end, E. Even if a
    # vCPU is preempted next to a clock read, s..e is inside the reads
    # and S..E is outside. Include QEMU's own write uncertainty too.
    upper = int(group[-1]["after_ns"]) - int(group[0]["before_ns"]) - SECOND
    if len(group) == 2:
        return None, upper
    return int(group[2]["before_ns"]) - int(group[1]["after_ns"]) - SECOND, upper


def agreement(failed, lower, upper):
    """A pass needs an upper bound. A miss needs an independent lower bound."""
    if upper < BOUND:
        return "conflict" if failed else "corroborated"
    if lower is not None and lower >= BOUND:
        return "corroborated" if failed else "conflict"
    return "uncertain"
