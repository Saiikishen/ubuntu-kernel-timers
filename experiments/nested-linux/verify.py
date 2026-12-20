"""Check serial export of the disposable Ubuntu host before importing results."""
import base64, gzip, hashlib, io, re, sys, tarfile
from pathlib import Path

root = Path(sys.argv[1])
raw = base64.b64decode(b"".join((root/"archive.b64").read_bytes().split()), validate=True)
log = (root/"console.log").read_text(errors="replace")
h = re.search(r"([a-f0-9]{64})  /tmp/run.tgz", log)
if not h or hashlib.sha256(raw).hexdigest() != h[1] or "HOST_DONE" not in log:
    raise ValueError("Incomplete serial transfer")
print(f"Verified {len(raw)}-byte serial export {h[1]}")
with gzip.GzipFile(fileobj=io.BytesIO(raw)) as zipped:
    stream = zipped.read(96 * 1024 * 1024 + 1)
if len(stream) > 96*1024*1024:
    raise ValueError("Oversized export")
dest = root / "received"
dest.mkdir()
with tarfile.open(fileobj=io.BytesIO(stream), mode="r:") as archive:
    for item in archive:
        if not re.fullmatch(r"(nsleep|oneshot)(/[a-zA-Z0-9][a-zA-Z0-9._-]*)*", item.name):
            raise ValueError(item.name)
        file = dest/item.name
        if item.isdir():
            file.mkdir()
        elif item.isreg():
            with file.open("xb") as f:
                f.write(archive.extractfile(item).read())
        else:
            raise ValueError(item.name)
print("Non-executable raw capture files at", dest)
