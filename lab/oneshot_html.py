"""Self-contained, filterable view of the regenerated marked one-shot cases."""
from html import escape
from statistics import median

from . import BOUND_NS as LIMIT

GUEST = {"baseline": "Stock", "custom": "Custom"}
TICK = {"default": "Default", "plain": "Default", "periodic": "Periodic tick"}
MODE = {"ABSTIME": "Absolute", "RELTIME": "Relative"}
FINDING = {"host_clock_stretch": "Clock stretch", "inconclusive": "Inconclusive", "within_limit": "Within limit"}
REASON = {"untraced": "No trace", "no_unique_candidate": "No unique match", "raw_uncertain": "RAW uncertain",
          "raw_conflict": "RAW disagrees", "stretch_insufficient": "Model inconclusive",
          "negative_residual": "Negative residual"}


def _finding(case):
    if int(case["late_ns"]) < LIMIT:
        return FINDING["within_limit"]
    return FINDING[case.get("diagnosis", "inconclusive")]


def _filter(name, label, options):
    choices = "".join(f'<option>{escape(value)}</option>' for value in sorted(set(options)))
    return (f'<label>{label}<select name="{name}"><option value="">All</option>'
            f'{choices}</select></label>')


def _details(case, finding):
    label = REASON.get(case.get("reason"), finding)
    if "raw_lower_ns" not in case:
        return label
    lower, upper = case["raw_lower_ns"], case["raw_upper_ns"]
    lines = [f'RAW upper bound only<br>{upper / 1e6:.6f} ms' if lower is None else
             f'RAW range<br>{lower / 1e6:.6f} to {upper / 1e6:.6f} ms']
    if case.get("lapic") == "candidate":
        stretch = int(case["stretch_est_ns"])
        model = int(case["deadline_late_est_ns"])
        observed = int(case["late_ns"])
        lines.extend([f'Modeled delay<br>{model / 1e6:.6f} ms',
                      f'Estimated stretch<br>{stretch / 1e6:.6f} ms',
                      f'After subtracting stretch<br>Guest {(observed - stretch) / 1e6:.6f} ms'
                      f'<br>Model {(model - stretch) / 1e6:.6f} ms'])
        if min(observed, model) < stretch:
            lines.append("Negative residual. The estimate cannot establish a cause.")
    else:
        lines.append('No unique host timer estimate.')
    return f'<details><summary>{label}</summary>{"".join(f"<div>{line}</div>" for line in lines)}</details>'


def _row(i, case):
    delay = int(case["late_ns"])
    tick = TICK[case["treatment"]]
    clock = escape(case["clock"])
    mode = MODE[case["flags"]]
    finding = _finding(case)
    countdown = case.get("final_mono_ns")
    cells = [escape(case["pair"]), tick, GUEST[case["guest"]], clock, mode,
             f'{delay / 1e6:.6f}', f'{int(case["raw_excess_ns"]) / 1e6:.6f}',
             f'{int(countdown) / 1e6:.3f}' if countdown else "—",
             escape(case.get("lapic") or "Untraced"), _details(case, finding)]
    return (f'<tr id="case-{i}" data-delay="{delay}" data-tick="{tick}" data-pair="{cells[0]}" '
            f'data-clock="{clock}" data-mode="{mode}" data-finding="{finding}">'
            + "".join(f"<td>{value}</td>" for value in cells)
            + ('<td class="late">Fail</td>' if delay >= LIMIT else '<td>Pass</td>') + '</tr>')


def _band(tick, guest, cases, maximum):
    points, delays = [], []
    for i, case in enumerate(cases):
        if TICK[case["treatment"]] != tick or case["guest"] != guest:
            continue
        delay = int(case["late_ns"])
        title = f'Pair {case["pair"]} · {case["clock"]} · {MODE[case["flags"]]} · {delay / 1e6:.6f} ms'
        # Only the horizontal position encodes a measurement. Spread overlapping dots vertically.
        points.append(f'<a href="#case-{i}" title="{escape(title)}" tabindex="-1" '
                      f'style="left:{100 * delay / maximum:.7f}%;top:{14 + len(delays) * 31 % 73}%"></a>')
        delays.append(delay)
    if not delays:
        return ""
    failed = sum(d >= LIMIT for d in delays)
    return f"""<div class="band {guest}"><span>{tick}</span><strong>{GUEST[guest]}</strong>
<div class="track" aria-hidden="true">{''.join(points)}</div>
<span class="median">{median(delays) / 1e6:.3f} ms</span>
<strong class="failures">{failed} / {len(delays)}</strong></div>"""


def render(cases: list[dict[str, str]]) -> str:
    """Render only COM2-marked cases. The plot and table also work without JS."""
    if not cases:
        raise ValueError("No marked one-shot cases to display")
    cases = sorted(cases, key=lambda c: (c["pair"], c["clock"], c["flags"], c["guest"]))
    # Use at least 100 ms of range. Longer outliers must stay visible.
    step = max(20, (max(int(c["late_ns"]) for c in cases) + 4_999_999) // 5_000_000)
    maximum = step * 5_000_000
    scale = "".join(f'<span style="left:{i * 20}%">{i * step}</span>' for i in range(6))
    bands = "".join(_band(tick, guest, cases, maximum)
                    for tick in ("Default", "Periodic tick") for guest in GUEST)
    findings = [_finding(c) for c in cases]
    failed = sum(int(c["late_ns"]) >= LIMIT for c in cases)
    supported = findings.count(FINDING["host_clock_stretch"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>One-shot timer latency | TimerLab</title>
<style>{_CSS}</style></head>
<body><main>
<header>TimerLab &nbsp; / &nbsp; set-timer-lat</header>
<h1>One-shot timer latency</h1>
<p>Each timer requested one second. A guest delay of <b>40 ms or more</b> fails the latency check.</p>
<form hidden data-limit="{LIMIT}">
{_filter("pair", "Pair", (c["pair"] for c in cases))}
{_filter("tick", "Guest setting", (TICK[c["treatment"]] for c in cases))}
{_filter("clock", "Clock", (c["clock"] for c in cases))}
{_filter("mode", "Mode", (MODE[c["flags"]] for c in cases))}
{_filter("finding", "Finding", findings)}
<button type="button">Reset filters</button></form>
<div role="status" aria-live="polite" class="metrics">
<span><b id="count">{len(cases)}</b>Selected timers</span>
<span><b id="failed">{failed}</b>Guest failures</span>
<span><b id="supported">{supported}</b>Clock stretch supported</span>
<span><b id="unresolved">{failed - supported}</b>Inconclusive failures</span></div>
<p id="empty" hidden>No timers match these filters. Try another combination or reset the filters.</p>
<figure><figcaption>Guest delay in milliseconds</figcaption>
<div class="scroll" tabindex="0" role="region" aria-label="Delay chart and per-kernel totals">
<div class="chart" style="--limit:{100 * LIMIT / maximum:.7f}%">
<div class="band headings"><span>Setting</span><span>Kernel</span>
<div class="scale">{scale}</div><span>Median</span><span>Failed / total</span></div>
{bands}</div></div>
<p>Each dot links to a measurement. Where dots overlap, select a pair, clock and mode to
isolate one timer per kernel. The dashed line marks 40 ms. Default combines runs with and
without KVM event tracing. Periodic tick uses <code>nohz=off</code>.</p></figure>
<h2>Measurement details</h2>
<p>Only inner markers can establish a late RAW interval. Legacy outer markers
include time outside the guest clock reads and provide an upper bound only.
Clock stretch also requires a matched host timer and both residuals in [0, 40) ms.</p>
<p>Expand a finding to inspect the RAW time bounds and any estimate of the extra delay
from the host clock. The subtraction holds all other delays fixed. Countdown is the
final adjusted host interval for a candidate timer. A dash means no unique estimate was available.</p>
<div class="scroll" tabindex="0" role="region" aria-label="Individual one-shot measurements">
<table><thead><tr><th>Pair</th><th>Setting</th><th>Kernel</th><th>Clock</th><th>Mode</th>
<th>Delay (ms)</th><th>Outer RAW (ms)</th><th>Countdown (ms)</th><th>LAPIC match</th><th>Finding</th><th>Result</th>
</tr></thead><tbody>
{''.join(_row(i, case) for i, case in enumerate(cases))}
</tbody></table></div></main><script>{_SCRIPT}</script></body></html>"""


_SCRIPT = """
const form = document.querySelector('form');
const rows = [...document.querySelectorAll('tbody tr')];
const limit = Number(form.dataset.limit);
function update() {
    const selected = [...new FormData(form)];
    for (const row of rows) {
        row.hidden = selected.some(([key, value]) => value && row.dataset[key] !== value);
    }
    const visible = rows.filter(row => !row.hidden);
    const failed = visible.filter(row => Number(row.dataset.delay) >= limit).length;
    const supported = visible.filter(row => row.dataset.finding === 'Clock stretch').length;
    document.getElementById('count').textContent = visible.length;
    document.getElementById('failed').textContent = failed;
    document.getElementById('supported').textContent = supported;
    document.getElementById('unresolved').textContent = failed - supported;
    document.getElementById('empty').hidden = visible.length !== 0;
    for (const track of document.querySelectorAll('.track')) {
        const band = track.parentElement;
        const delays = [];
        for (const point of track.children) {
            const row = document.getElementById(point.hash.slice(1));
            point.hidden = row.hidden;
            if (!row.hidden) delays.push(Number(row.dataset.delay));
        }
        const n = delays.length;
        band.hidden = n === 0;
        if (!n) continue;
        delays.sort((a, b) => a - b);
        const middle = (delays[Math.floor((n - 1) / 2)] + delays[Math.floor(n / 2)]) / 2;
        band.querySelector('.median').textContent = (middle / 1e6).toFixed(3) + ' ms';
        band.querySelector('.failures').textContent = delays.filter(d => d >= limit).length + ' / ' + n;
    }
}
form.hidden = false;
update();
form.addEventListener('change', update);
form.querySelector('button').addEventListener('click', () => { form.reset(); update(); });
"""


_CSS = """
* { box-sizing:border-box }
[hidden] { display:none !important }
body { margin:0; background:#f5f8fa; color:#142e43; font:16px/1.5 system-ui,sans-serif; font-variant-numeric:tabular-nums }
main { max-width:1200px; margin:auto; padding:clamp(1rem,4vw,3.5rem) 3vw }
header, label { color:#00675d; font-weight:700; font-size:.85rem }
h1 { font-size:clamp(2rem,5vw,3rem); letter-spacing:-.04em; margin:.3rem 0 }
h2,figcaption { font-size:1.2rem; font-weight:700; margin:0 0 .6rem }
p { margin:.5rem 0 1.2rem; max-width:85ch; color:#465f72 }
form { display:flex; flex-wrap:wrap; align-items:end; gap:1rem; margin:2rem 0 1rem }
label { flex:1 1 auto; min-width:0 }
.metrics { display:grid; grid-template-columns:repeat(4,1fr); padding:1rem 0; margin:1rem 0;
    background:#142e43; color:#d8e8f2; border-radius:.6rem }
.metrics span { padding:0 1.25rem }
.metrics span+span { border-left:1px solid #456477 }
.metrics b { display:block; line-height:1.15; color:white; font-size:1.7rem }
#supported { color:#7de3c8 }
#failed { color:#ffc398 }
@media(max-width:720px) {
    form { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:.75rem; margin:1rem 0 }
    label:has([name=clock]) { grid-column:1/-1 }
    .metrics { grid-template-columns:1fr 1fr; gap:1rem 0 }
    .metrics span:nth-child(odd) { border-left:none }
}
select,button { display:block; margin-top:.3rem; padding:.6rem; font:inherit; font-weight:500;
    background:white; color:#142e43; border:1px solid #97aebd; border-radius:.35rem; width:100% }
button { background:#142e43; color:white; cursor:pointer; font-size:.85rem; width:auto }
@media(max-width:720px) { button { width:100%; grid-column:1/-1 } }
:focus-visible { outline:3px solid #1767c4; outline-offset:2px }
figure { margin:.6rem 0 2rem; padding:1.25rem; background:white; border:1px solid #d3e0e6; border-radius:.65rem }
figure p,[role=status] { margin-bottom:0; font-size:.9rem }
.scroll { overflow:auto }
.chart { min-width:720px; padding-bottom:.5rem }
.band { display:grid; align-items:center; grid-template-columns:7rem 5rem 1fr 7rem 7rem; font-size:.9rem;
    border-bottom:1px solid #dbe4ea; color:#00675d; min-height:3.6rem }
.custom { color:#9b3f16 }
.band>:nth-last-child(-n+2) { text-align:right }
.headings { color:#465f72; font-size:.8rem; min-height:2.2rem }
.scale { position:relative }
.scale span { position:absolute; transform:translate(-50%,-50%) }
.track { position:relative; height:100%; background:linear-gradient(to right,#edf7f5 var(--limit),#fff3ed var(--limit)) }
.track::before { position:absolute; inset:0 auto 0 var(--limit); content:""; border-left:2px dashed #bd3611 }
.track a { position:absolute; transform:translate(-50%,-50%); width:.55rem; height:.55rem;
    background:currentColor; color:inherit; opacity:.72; border-radius:50% }
.track a:hover { opacity:1; outline:2px solid #142e43; z-index:1 }
table { border-collapse:collapse; width:100%; background:white; white-space:nowrap; font-size:.82rem }
th,td { text-align:left; vertical-align:top; padding:.65rem; border-bottom:1px solid #dbe4ea }
th { color:white; background:#142e43 }
td:nth-child(n+6):nth-child(-n+8),th:nth-child(n+6):nth-child(-n+8) { text-align:right }
td:last-child { color:#00675d; font-weight:700 }
td.late:last-child { color:#a12b12 }
tbody tr:hover,tr:target { background:#fff1c9 }
tr { scroll-margin-top:30vh }
summary { cursor:pointer; color:#00675d; font-weight:600 }
details div { margin-top:.5rem; font-size:.77rem; color:#334e62 }
@media screen and (max-width:780px) {
    figure { padding:1rem }
    .chart { min-width:0; padding:.5rem 1rem }
    .band { grid-template-columns:1fr 1fr; gap:.25rem; padding:.6rem 0; font-size:.83rem }
    .band>strong:nth-child(2) { text-align:right }
    .band .track,.band .scale { grid-column:1/-1; height:3rem }
    .band .scale { height:1.2rem; align-content:center }
    .headings { min-height:0; padding:0 0 .25rem }
    .headings>span { display:none }
    .band .median { text-align:left }
    .median::before { content:"Median " }
    .failures::after { content:" failed" }
}
@media print { form { display:none } main { padding:0 } .scroll { overflow:visible }
    .chart { min-width:0 } figure { break-inside:avoid } th,td { padding:2px; font-size:7pt } }
"""
