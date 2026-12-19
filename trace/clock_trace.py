"""Read marked WSL clock probes, distinguishing a quiet trace from lost data."""

from pathlib import Path
import re
from typing import NamedTuple


class Event(NamedTuple):
    task: str
    tid: str
    ns: int
    name: str
    detail: str


LINE = re.compile(
    r"\s*(.+?)-(\d+)\s+(?:\(\s*[^)]*\)\s+)?\[\d+\]\s+[^:]*?\s+"
    r"(\d+)\.(\d{1,9}):\s+(\w+):\s*(.*?)\s*"
)


def read_capture(path: Path, marker: str):
    stats = (path.parent / "stats.txt").read_text()
    # Both collectors save one block per CPU. Partial statistics or a nonzero
    # counter make it impossible to distinguish dropped writes from silence.
    blocks = re.split(r"^cpu\d+\s*$", stats, flags=re.M)
    for block in blocks[1:] or blocks:
        for key in ("overrun", "commit overrun", "dropped events"):
            values = re.findall(rf"^{key}:\s*(\d+)\s*$", block, re.M)
            if values != ["0"]:
                raise ValueError(f"missing or nonzero host trace counter: {key}")

    events = []
    text = path.read_text()
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        match = LINE.fullmatch(line)
        if not match:
            raise ValueError(f"malformed or lost ftrace record in {path.name}: {line}")
        task, tid, sec, frac, name, detail = match.groups()
        ns = int(sec) * 10**9 + int(frac.ljust(9, "0"))
        if events and ns < events[-1].ns:
            raise ValueError("host event timestamps regressed")
        events.append(Event(task, tid, ns, name, detail))

    counts = re.search(r"entries-in-buffer/entries-written:\s*(\d+)/(\d+)", text)
    if counts and not (int(counts[1]) == int(counts[2]) == len(events)):
        raise ValueError("incomplete host trace records")
    markers = [i for i, e in enumerate(events) if e.name == "tracing_mark_write"]
    if [events[i].detail for i in markers] != [marker + "_BEGIN", marker + "_END"]:
        raise ValueError(f"missing, duplicate or out-of-order {marker} recording boundaries")
    begin, end = markers
    if events[begin].tid != events[end].tid or events[begin].ns >= events[end].ns:
        raise ValueError(f"mismatched {marker} recording boundaries")
    return events[begin].ns, events[end].ns, events[begin+1:end]
