"""Require Debian prerelease ordering while retaining the Python CLI version."""
from pathlib import Path
import runpy
import subprocess

version = runpy.run_path(str(Path("lab/__init__.py")))["VERSION"]
debian_version = subprocess.check_output(["dpkg-parsechangelog", "-SVersion"], text=True).strip()
if debian_version.rsplit("-", 1)[0] != version.replace(".dev", "~dev"):
    raise SystemExit(f"Debian version {debian_version} does not match TimerLab {version}")
