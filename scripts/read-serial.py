"""Recover the flat guest result archive from a QEMU serial transcript."""

import argparse
import base64
import io
from pathlib import Path
import re
import tarfile


def extract(log, destination):
    lines = log.read_bytes().splitlines()
    begin = b"TIMERLAB_RESULT_BEGIN"
    end = b"TIMERLAB_RESULT_END"
    if lines.count(begin) != 1 or lines.count(end) != 1:
        raise ValueError("guest did not emit exactly one complete result archive")
    start, stop = lines.index(begin) + 1, lines.index(end)
    if stop <= start:
        raise ValueError("guest result archive is empty")
    payload = base64.b64decode(b"".join(lines[start:stop]), validate=True)
    contents = {}
    total_size = 0
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        for entry in archive:
            if entry.isdir() and entry.name in (".", "./"):
                continue
            name = entry.name.removeprefix("./")
            if (not entry.isreg() or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name)
                    or name in contents or (destination / name).exists()):
                raise ValueError(f"unexpected guest archive entry {entry.name!r}")
            total_size += entry.size
            if total_size > 32 * 1024 * 1024:
                raise ValueError("guest result data exceeds 32 MiB")
            contents[name] = archive.extractfile(entry).read()
    required = {"kernel-release.txt", "runner-exit.txt", "timers.tap"}
    if not required.issubset(contents):
        raise ValueError(f"missing guest results: {sorted(required - contents.keys())}")
    for name, data in contents.items():
        with (destination / name).open("xb") as output:
            output.write(data)
    print(f"Collected {len(contents)} guest result files in {destination}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("serial_log", type=Path)
    parser.add_argument("result_dir", type=Path)
    args = parser.parse_args()
    try:
        extract(args.serial_log, args.result_dir)
    except (ValueError, OSError, tarfile.TarError, EOFError) as error:
        parser.exit(1, f"{args.serial_log}: {error}\n")
