"""Render the published five-boot Linux study with its earlier WSL controls."""
import argparse
import json
import sys
from pathlib import Path
from html import escape

root = Path(__file__).resolve().parents[1]
out = root / "results/linux-kvm"
sys.path.insert(0, str(root))
from lab.linux_shot import analyze
from lab.linux_sleep import analyze as sleep_analyze

def report(name):
    return json.loads((out / name / "report.json").read_text(encoding="utf-8"))

def data(name):
    results = report(name)
    if any(t["reference"]["differences"] for t in results["trials"]):
        raise ValueError(f"Inputs differ from the published controls for {name}")
    return [t["measurement"] for t in results["trials"]]

archive = root / "results/oneshot/07"
ref = [analyze(archive/v) for v in ("baseline","custom")]
fresh, nested = data("wsl-control"), data("paired-ubuntu")
hosts = [("Archived WSL",ref),("Current WSL",fresh),("Nested Ubuntu",nested)]
columns = [m for label, pair in hosts for m in pair]
for m in columns:
    if [(r["clock"], r["mode"]) for r in m["rows"]] != [(r["clock"],r["mode"]) for r in ref[0]["rows"]]:
        raise ValueError("Clock and mode order changed")
sleep = report("ubuntu-sleep")["trials"][0]["measurement"]
old = sleep_analyze(root / "results/tick-nsleep/controls/default")
if report("ubuntu-sleep")["trials"][0]["reference"]["differences"]:
    raise ValueError("Sleep inputs differ from the published control")

def table():
    def line(label, vals, tag="td"):
        return "<tr><th scope=row>" + label + "</th>" + "".join(f"<{tag}>{v}</{tag}>" for v in vals) + "</tr>"
    output = ['<div class="scroll" tabindex=0><table><thead><tr><th scope=col>Host</th>']
    output.extend(f'<th colspan=2 scope=colgroup>{label}</th>' for label, _ in hosts)
    output.extend(["</tr>",line("Kernel",["Stock","Custom"]*3,"th"),"</thead><tbody>"])
    output.append(line("Failed at ≥40 ms", [f'<strong>{m["failed"]} / 12</strong>' for m in columns]))
    output.append(line("Median delay (ms)", [f'{m["median_ns"]/1e6:.3f}' for m in columns]))
    output.append(line("Worst delay (ms)", [f'{m["maximum_ns"]/1e6:.3f}' for m in columns]))
    output.append(line("RAW confirms pass", [f'{m["marker_agreement"]} / 12' for m in columns]))
    output.append(line("Host ms / RAW s", [f'{m["median_host_rate"]:.3f}' for m in columns]))
    return ''.join(output)+"</tbody></table></div>"

def timeline():
    max_ms = max(max(r["observed_ns"],r["raw_upper_ns"])/1e6 for m in columns for r in m["rows"])
    scale = max(140,((int(max_ms)//20)+1)*20)
    result = ['<div class="scroll" tabindex=0><table><thead><tr><th>Clock and mode</th>']
    result.extend(f'<th colspan=2 scope=colgroup>{label}</th>' for label,_ in hosts)
    result.extend(["</tr><tr><th>Excess (ms)</th>", "<th>Stock</th><th>Custom</th>"*3, "</tr></thead><tbody>"])
    for readings in zip(*(m["rows"] for m in columns),strict=True):
        row = readings[0]
        label = row["clock"].replace("CLOCK_","").replace("_"," ").title()
        mode = "abs" if row["mode"]=="ABSTIME" else "rel"
        result.append(f'<tr><th scope=row>{escape(label)} · {mode}</th>')
        for case in readings:
            bounds = [case[key]/1e6 for key in ("observed_ns","raw_upper_ns")]
            title = ("Guest %.6f ms. Host RAW at most %.6f ms. " % tuple(bounds)
                     + f'Rate {case["host_mono_ms_per_raw_s"]:.3f} host ms per RAW second. ' + case["external"])
            result.append(f'<td class="bar" title="{escape(title)}">')
            for kind,val in zip(("measured","upper"),bounds):
                tone = "miss" if val>=40 else "ok"
                result.append(f'<span class="{kind} {tone}" style="--width:{100*val/scale:.3f}%">{val:.3f}</span>')
            result.append("</td>")
        result.append("</tr>")
    return f'<div style="--mark:{4000/scale:.3f}%">' + ''.join(result)+"</tbody></table></div></div>"

def sleep_row(label,m):
    return (f'<tr><th scope=row>{label}</th><td>{m["one_second_failed"]} / {m["one_second_groups"]}</td>'
            f'<td>{m["failed_groups"]} / {m["groups"]}</td><td>{m["maximum_ns"]/1e6:.3f} ms</td>'
            f'<td>{m["host_mono_ms_per_raw_s"]:.3f}</td></tr>')

style = """
* {box-sizing:border-box}
body {margin:0;background:#f4f7f8;color:#142e43;font:16px/1.52 system-ui,sans-serif}
main {max-width:1120px;margin:auto;padding:36px 4% 60px}
header {color:#03675b;font-weight:bold;letter-spacing:.09em;font-size:.8rem;text-transform:uppercase}
h1 {font-size:clamp(2rem,4vw,2.9rem);line-height:1.1;letter-spacing:-.04em;margin:12px 0}
h2 {font-size:1.35rem;margin:2rem 0 .5rem}
p {max-width:86ch;color:#39546a;margin:.6rem 0 1.15rem}
aside {border-left:4px solid #c75828;padding:.9rem 1.2rem;background:#fff1e8;margin-top:1rem}
.scroll {overflow-x:auto;border-radius:.4rem}
table {border-collapse:collapse;min-width:790px;width:100%;background:white;font-variant-numeric:tabular-nums;font-size:.9rem}
th,td {padding:.58rem .65rem;border-bottom:1px solid #dde5ec;text-align:right}
th:first-child {text-align:left;width:23%;white-space:nowrap}
th[colspan] {text-align:center}
thead {background:#153248;color:white}
thead tr+tr {background:#284b60}
td {width:12.8%}
thead th+th,td {border-left:1px solid #dde5ec}
strong {font-size:1.12rem}
a {color:#006257;font-weight:650}
label {margin-right:1rem;cursor:pointer;display:inline-block;padding-bottom:.75rem}
input {accent-color:#066557}
.bar {padding:.3rem .42rem}
.bar span {display:block;position:relative;padding:.14rem .25rem;background:linear-gradient(to right,var(--shade) var(--width),transparent var(--width))}
.bar span:before {content:"";position:absolute;top:0;bottom:0;left:var(--mark);border-left:1px dashed #a03f12}
.ok {--shade:#c6eee7}
.miss {--shade:#ffd5bc;font-weight:700;color:#812704}
tr:hover td {background-color:#f2f9fa}
body[data-view=measured] span:not(.measured),body[data-view=upper] span:not(.upper) {display:none}
.links {display:flex;flex-wrap:wrap;gap:1.6rem}
@media print {main {padding:0} table {min-width:0;font-size:9pt} .bar {white-space:nowrap} label {display:none}}
"""
count = report("paired-ubuntu")["one_shot_pairs"][0]["overlapping"]
text = f"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">
<title>Linux and WSL timer measurements | TimerLab</title><style>{style}</style>
<body data-view=measured><main>
<header>TimerLab / Linux host experiment</header>
<h1>Did the timer delays return?</h1>
<p>The custom kernel missed {fresh[1]["failed"]} of 12 deadlines directly under WSL and met all 12 under the nested Ubuntu host.
Its median delay dropped from {fresh[1]["median_ns"]/1e6:.3f} to {nested[1]["median_ns"]/1e6:.3f} ms.
The stock guest missed three in the nested run, all on alarm clocks.</p>
<aside><b>Scope of the experiment</b><br>All measurements came from the same Windows computer.
The nested path was Windows → WSL2 → Ubuntu 6.8.0-155-generic with KVM → guest.
It tests a different immediate KVM host, while retaining WSL underneath. An independent Linux boot remains untested.</aside>
<h2>One-shot timers</h2>
<p>Each column represents one boot. Both guest kernels, the Ubuntu image, QEMU, timestamp shim, test executable
and recorded VM settings match the archived experiment. Each timer requested one second.</p>
{table()}
<p>A host rate of 1,000 ms per RAW second indicates agreement between the immediate host’s adjusted and raw clocks.
For the custom guest in the current WSL run, all nine failures occurred at rates between 916.554 and 950.740.
The three passes occurred at rates of about 1,000 or higher. That association is consistent with the slow host clock explanation.</p>
<p>
The three stock misses occurred with rates between 999.765 and 1,000.008 ms per RAW second.
The earlier slowdown to roughly 917 ms per second did not recur on that host.</p>
<h2>Inspect each wait</h2>
<p>Orange cells reach the 40 ms threshold. The dashed line marks that limit.
These archived markers enclose the guest clock reads. Their RAW upper bound can confirm a pass.
It cannot confirm a failure because a vCPU may pause between a marker and the clock read. Hover for precise values.</p>
<label><input type=radio name=metric value=measured checked> Guest delay</label>
<label><input type=radio name=metric value=upper> RAW upper bound</label>
{timeline()}
<p>Abs means an absolute deadline. Rel means a relative wait. The guest selftest determines pass or fail.
In the nested run, two guest passes crossed 40 ms
on the host marker path. It includes work outside the measured guest interval. {count} of 12 matching
clock and mode windows overlapped in time, compared with five in the current WSL pair. These boots cannot establish a kernel performance ranking.</p>
<h2>Stock sleep control</h2>
<p>Each group averages ten sleeps. The test fails above 40 ms. An early failure can stop later groups from running.
The custom configuration disables the I/O permission needed by this probe.</p>
<div class=scroll tabindex=0><table><thead><tr><th>Host</th><th>Failed at 1 s</th><th>All failures</th><th>Worst mean</th><th>Host ms / RAW s</th></tr></thead>
<tbody>{sleep_row("Archived WSL",old)}{sleep_row("Nested Ubuntu",sleep)}</tbody></table></div>
<p><b>The nested sleep assessment is INCONCLUSIVE.</b> The relative CLOCK_BOOTTIME_ALARM loop
averaged 40.197 ms late. The ten individual calls averaged 34.084 ms late, and two exceeded 40 ms.
The guest brackets averaged 6.069 ms per call. Subtracting these intervals leaves 34.128 ms of excess.
QEMU's two port logfile writes together averaged just 0.132 ms per call. VM exits, emulation and
scheduling can also contribute to the guest brackets.
An uninstrumented test would be needed to establish how much delay would remain.</p>
<p>One additional sleep group passed in the guest and exceeded the limit on the RAW marker path.
The <a href="ubuntu-sleep/01-nsleep-baseline/archive-recovery.txt">guest watchdog warning</a> arrived
during serial export at guest time 199 seconds, after the last sleep at 151 seconds. The reader removed
the interleaved message and verified the compressed archive. The last sleep marker arrived around
169 seconds after the nested host booted. The first host
<a href="ubuntu-sleep/outer-console.log">watchdog warning</a> at 245 seconds reported a virtual CPU
stalled for 26 seconds during export. Both transferred archives passed their SHA-256 checks.</p>
<h2>Measurement files</h2><div class=links>
<a href="paired-ubuntu/report.md">Nested one-shot</a>
<a href="ubuntu-sleep/report.md">Stock sleep</a>
<a href="wsl-control/report.md">Current WSL</a>
<a href="ubuntu-sleep/01-nsleep-baseline/nsleep-clock-samples.tsv">Sleep samples</a>
<a href="../../LINUX.md">Linux instructions</a></div>
<p>These reports show timing intervals. They cannot separate delays in the guest kernel, virtual timer delivery and outer scheduling.
The incomplete first attempt was excluded. The runs used no network interfaces in the guests and made no host time adjustments.</p>
</main><script>document.querySelectorAll('input').forEach(i=>i.onchange=()=>document.body.dataset.view=i.value)</script></body></html>"""
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare the saved HTML without writing")
    path = out / "index.html"
    if parser.parse_args().check:
        if path.read_text(encoding="utf-8") != text:
            parser.error("Saved comparison differs. Rebuild with scripts/build-linux-view.py")
    else:
        path.write_text(text, encoding="utf-8", newline="\n")
