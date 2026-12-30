"""A portable stress report with native HTML controls and no network dependencies."""
from html import escape
from statistics import median

from .stress_summary import LABEL, MS


METRICS = (("median_ns", "Median"), ("p95_ns", "95th percentile"), ("maximum_ns", "Worst"))


def _chart(rows, key, title):
    biggest = max(1, max(row[key] for row in rows))
    bars = []
    for profile in dict.fromkeys(r["profile"] for r in rows):
        bars.append(f'<div class="group"><b>{LABEL[profile]}</b><div>')
        for row in rows:
            if row["profile"] != profile:
                continue
            variant = row["variant"]
            length = 100 * row[key] / biggest
            bars.append(f'<div class="bar {variant}"><span>{LABEL[variant]}</span>'
                        f'<div><i style="width:{length:.3f}%"></i></div>'
                        f'<strong>{row[key]/MS:.3f}</strong></div>')
        bars.append("</div></div>")
    return (f'<section class="plot {key}" aria-label="{title} delay in milliseconds">'
            f'<div class="axis">0 to {biggest/MS:.3f} ms</div>{"".join(bars)}</section>')


def _detail(comparison):
    """Keep both guest and host estimates visible for every within-round pair."""
    pairs = comparison["pairs"]
    label = LABEL[comparison["variant"]] + " · " + LABEL[comparison["profile"]]
    rows = []
    for p in pairs:
        reasons = []
        if not p["rate_ok"]:
            reasons.append("Clock rate")
        if not p["raw_ok"]:
            reasons.append("RAW verdict")
        lo, hi = p["raw_delta_low_ns"], p["raw_delta_high_ns"]
        if lo is None or hi is None:
            reasons.append("No inner bounds")
            bounds = "Unavailable"
        else:
            bounds = f"{lo/MS:+.3f} to {hi/MS:+.3f}"
        reason = ", ".join(reasons) or "Eligible"
        rows.append(f'<tr><td>{p["round"]}</td><td>{escape(p["clock"])}</td>'
                    f'<td>{escape(p["mode"])}</td><td>{p["idle_ns"]/MS:.3f}</td>'
                    f'<td>{p["loaded_ns"]/MS:.3f}</td><td>{p["delta_ns"]/MS:+.3f}</td>'
                    f'<td>{bounds}</td>'
                    f'<td>{reason}</td></tr>')
    return (f'<details><summary>{label} <span>{len(rows)} pairs</span></summary>'
            '<div class="scroll"><table><thead><tr><th>Round</th><th>Clock</th><th>Mode</th>'
            '<th>Idle</th><th>Loaded</th><th>Change</th><th>RAW change bounds</th>'
            f'<th>Clock check</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></details>')


def render(report):
    plan, rows = report["plan"], report["summary"]
    variants = plan["variants"]
    total = sum(r["count"] for r in rows)
    misses = sum(r["failed"] for r in rows)
    labels = " &nbsp; · &nbsp; ".join(f'{LABEL[v]} {escape(next(r["kernel"] for r in rows if r["variant"] == v))}'
                                       for v in variants)
    tabs = "".join(f'<input id="{key}" name="metric" type="radio"{" checked" if i == 0 else ""}>'
                   f'<label for="{key}">{title}</label>' for i, (key, title) in enumerate(METRICS))
    charts = "".join(_chart(rows, key, title) for key, title in METRICS)
    table = []
    for r in rows:
        v, p = r["variant"], r["profile"]
        workers = [t["load"]["cpu_seconds_per_second"] for t in report["trials"]
                   if t["variant"] == v and t["profile"] == p and t["load"]]
        cpu = f'{median(workers):.3f}' if workers else "—"
        change = "Idle" if p == "idle" else f'{r["median_delta_ns"]/MS:+.3f}'
        subset = "—" if p == "idle" else f'{r["eligible"]}/{r["count"]}'
        filtered = "—" if r["eligible_delta_ns"] is None else f'{r["eligible_delta_ns"]/MS:+.3f}'
        table.append(f'<tr><td>{LABEL[v]}</td><td>{LABEL[p]}</td><td>{r["failed"]}/{r["count"]}</td>'
                     f'<td>{change}</td><td>{subset}</td><td>{filtered}</td>'
                     f'<td>{r["median_local_interrupts"]:,.0f}</td><td>{cpu}</td></tr>')
    details = "".join(_detail(c) for c in report["comparisons"])
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>TimerLab · Delays under load</title><style>{STYLE}</style>
<main><header><div>TimerLab &nbsp; / &nbsp; {escape(plan['host']['kind'])} &nbsp; / &nbsp; {escape(plan['setting'])} ticks</div>
<h1>Timer delays under load</h1><p>{labels}</p>
<p><b>{misses} of {total}</b> one-second waits reached 40 ms of excess delay.
{len(report['trials'])} boots across {plan['repeats']} rounds.</p></header>
<section class="card"><h2>Delay beyond one second</h2>
<fieldset><legend>Choose a delay statistic</legend>{tabs}{charts}</fieldset>
<p>Time in milliseconds. The scale adjusts to each statistic. P95 uses nearest rank.
File I/O uses RAM-backed guest files.</p></section>
<h2>Changes from idle</h2>
<p>Each change is the median of loaded minus idle guest delays, matched by kernel, round, clock and mode.
A positive value means the guest measured a longer wait.</p>
<div class="scroll"><table><thead><tr><th>Kernel</th><th>Load</th><th>Misses</th><th>Change, ms</th>
<th>Eligible</th><th>Eligible change, ms</th><th>Local IRQs</th><th>CPU s/s</th></tr></thead>
<tbody>{''.join(table)}</tbody></table></div>
<p>Eligible pairs need two-sided RAW bounds and agreement with the host on both deadline verdicts.
Host clock rates must be within 5 ms
per raw second of 1,000 and each other. The last columns show median local timer interrupts per boot
and worker CPU seconds per elapsed second. A value near 2 means both vCPUs stayed busy.</p>
<h2>Inspect the paired waits</h2>
<p>All times are in ms. Legacy outer markers can support passes but leave the host change unavailable.
Even with inner markers, RAW bounds spanning zero cannot resolve the direction of change.
These comparisons describe separate guest boots.</p>
{details}</main></html>"""


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f4f6f8;color:#152838;font:16px/1.5 system-ui,sans-serif}
main{max-width:1060px;padding:32px 22px 60px;margin:auto}header div,.axis,summary span{font:600 13px/1.5 monospace;color:#516879}
h1{font-size:clamp(30px,5vw,48px);line-height:1.1;letter-spacing:-.045em;margin:13px 0}
h2{font-size:23px;letter-spacing:-.025em;margin:32px 0 10px}p{max-width:88ch;color:#40576b;margin:10px 0 18px}
.card,details,.scroll{border-radius:12px;background:white;border:1px solid #dbe4ea}
.card{padding:24px;margin-top:26px}.card h2{margin-top:0}.card p{font-size:14px;margin:14px 0 0}
fieldset{padding:0;margin:0;border:0;min-width:0}legend,input{position:absolute;opacity:0;width:1px;height:1px}
label{display:inline-block;background:#eef3f6;padding:7px 13px;border-radius:6px;margin:4px 4px 4px 0;cursor:pointer;font-size:14px}
input:checked+label{color:white;background:#162e43}input:focus-visible+label{outline:3px solid #e09934;outline-offset:2px}
.plot{display:none}#median_ns:checked~.median_ns,#p95_ns:checked~.p95_ns,#maximum_ns:checked~.maximum_ns{display:block}
.axis{text-align:right;margin:6px 0}.group{display:grid;grid-template-columns:100px auto;align-items:center;padding:9px 0;border-top:1px solid #e4eaee}
.bar{display:grid;grid-template-columns:64px 1fr 70px;align-items:center;gap:10px;font-size:14px;padding:2px 0}
.bar div{background:#f2f5f7;border-radius:3px}.bar i{display:block;height:14px;border-radius:3px;background:#245b9f}
.custom i{background:#00826e}.bar strong{text-align:right;font-variant-numeric:tabular-nums}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:14px;white-space:nowrap}
th,td{padding:10px 12px;text-align:right;border-bottom:1px solid #e7edef}th{color:#486076;background:#edf2f6}
td:nth-child(-n+2),th:nth-child(-n+2){text-align:left}tr:hover{background:#f3f9fa}
details{margin:9px 0}summary{padding:13px 16px;cursor:pointer;font-weight:600}summary span{float:right}details .scroll{border:0}
@media(max-width:600px){main{padding:18px 12px}.card{padding:15px}.group{display:block}.bar{grid-template-columns:52px 1fr 56px}label{padding:6px 8px}}
"""
