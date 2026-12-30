"""Verify the installed APT package offline, from outside the source tree."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

ASSETS = Path("/usr/share/timerlab")


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def main():
    require(os.geteuid() != 0, "Run this check as an ordinary user, without sudo.")
    require(ASSETS.is_dir() and not os.access(ASSETS, os.W_OK), "Expected read-only installed data")
    pkg = subprocess.check_output(["dpkg-query", "-W", "-f=${Version}", "timerlab"], text=True)
    with tempfile.TemporaryDirectory(prefix="timerlab-install-") as tmp:
        work = Path(tmp)
        state = work / "state with spaces"
        env = dict(os.environ, HOME=tmp, XDG_STATE_HOME=str(state), PATH="/usr/bin:/bin")

        def run(*args, code=0):
            p = subprocess.run(["timerlab", *args], cwd=work, env=env, capture_output=True,
                               encoding="utf-8", timeout=240)
            require(p.returncode == code, f"{args} exited {p.returncode}: {p.stdout[-500:]} {p.stderr[-500:]}")
            return p.stdout.strip()

        version = run("--version")
        require(version == "TimerLab " + pkg.rsplit("-", 1)[0].replace("~dev", ".dev"), "Version mismatch")
        print(f"PASS {version}, package {pkg}", flush=True)
        run("doctor", "--offline")
        run()
        runs = list((state / "timerlab/runs").glob("replay-*"))
        require(len(runs) == 1, "Expected a single default output")
        report = json.loads(run("report", runs[0], "--json"))
        require(report["status"] == "FAIL" and report["failed_clocks"] == 7 and
                sum(t["timers"] for t in report["trials"]) == 190, "Unexpected archived verdicts")
        print("PASS default replay, 190 timers and 7 expected archived clock failures", flush=True)
        run("replay", "--full", "--fail-on-regression", "--output", "full replay", code=3)
        full = json.loads(run("report", "full replay", "--json"))
        require(full["regression"]["status"] == "INCONCLUSIVE", "Unexpected full replay")
        shots = json.loads(run("report", "full replay/oneshot", "--json"))
        require(shots["paired"]["cases"] == 168 and (work / "full replay/oneshot/report.html").is_file(),
                "Incomplete one-shot replay")
        print("PASS full replay and 168 one-shot cases", flush=True)
        run("regress", "--fail-on-regression", "--output", "comparison", code=3)
        result = json.loads(run("report", "comparison", "--json"))
        require(result["status"] == "INCONCLUSIVE" and result["counts"]["unchanged"] == 9,
                "Unexpected suite comparison")
        run("regress", "--output", "comparison", code=2)
        run("regress", "--output", ASSETS / "results/forbidden", code=2)
        run("regress", "--output", ASSETS / "forbidden", code=2)
        print("PASS 9 unchanged selftests, existing and packaged outputs rejected", flush=True)
        run("regress", ASSETS / "results/clock-review/delay", "--fail-on-regression",
            "--output", "delay", code=1)
        injected = json.loads(run("report", "delay", "--json"))
        require(injected["status"] == "REGRESSION" and injected["counts"]["regression"] == 7
                and injected["measurements"]["custom_failed"] == 36, "Expected injected 60 ms regression")
        print("PASS recorded kernel delay regression", flush=True)
        run("analyze", ASSETS / "results/stress", "--output", "stress")
        report = json.loads(run("report", "stress", "--json"))
        require(len(report["trials"]) == 32 and sum(s["count"] for s in report["summary"]) == 384,
                "Unexpected stress report")
        print("PASS stress replay, 384 measurements across 32 VM boots", flush=True)
    verify = subprocess.run(["dpkg", "--verify", "timerlab"], capture_output=True, text=True)
    require(verify.returncode == 0 and not verify.stdout and not verify.stderr, f"Verification: {verify}")
    print("PASS package file verification")


if __name__ == "__main__":
    main()
