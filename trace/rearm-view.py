"""Write a standalone, offline viewer for the LAPIC replay tables."""
import argparse
import csv
import json
from pathlib import Path


def render(folder):
    def read(name):
        with (folder/(name+".tsv")).open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f, delimiter="\t"))

    cases = {r["case"]: dict(r, events=[]) for r in read("cases")}
    for event in read("arms"):
        cases[event["case"]]["events"].append(event)
    pairs = [[cases[r["baseline"]], cases[r["custom"]]] for r in read("matched")]
    if not pairs:
        raise ValueError("no pairs to display")
    # All inserted values are read as data. No capture text enters HTML markup.
    raw = json.dumps(pairs, separators=(",", ":")).replace("<", "\\u003c")
    return PAGE.replace("DATA_HERE", raw)


PAGE = r"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>TimerLab • LAPIC rearming</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;max-width:1100px;padding:32px 22px 80px;font:16px/1.5 system-ui,sans-serif;color:#172a36;background:#f6f8fa}
h1{font-size:clamp(26px,4vw,39px);line-height:1.16;margin:10px 0}h2{font-size:19px;margin:0 0 10px}
small,th{font-size:12px;letter-spacing:.06em;color:#455e6c}p{margin:10px 0 18px;max-width:94ch}
nav,article{background:white;border:1px solid #d9e2e8;border-radius:12px;padding:18px;margin:16px 0}
nav{display:flex;gap:8px;align-items:center;flex-wrap:wrap}select,button{color:inherit;font:inherit;border:1px solid #abc0cf;background:white;border-radius:7px;padding:7px;max-width:100%}
button{cursor:pointer}select{flex:1}button:hover{background:#edf4f8}
#note,.info,summary{color:#425968;font-size:14px}summary{cursor:pointer;padding:10px 0;font-weight:600}
.grid{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums;text-align:right}
td,th{padding:6px 10px;border-bottom:1px solid #e8edf1;white-space:nowrap}td:last-child,th:last-child{text-align:left}
tr.near{background:#e0f5ee}svg{display:block;width:100%;min-width:675px}h2 span{font-weight:500}
</style>
<small>TIMERLAB &nbsp; / &nbsp; QEMU &amp; KVM &nbsp; / &nbsp; WSL2</small>
<h1>When did each guest set the deadline?</h1>
<p>Compare one second of guest time on two kernels. Each blue mark is a write to the local timer on the vCPU that delivered the candidate interrupt. Green marks are close to the final programmed target.</p>
<nav><button id="back" aria-label="Previous pair">←</button><select id="pair" aria-label="Clock and round"></select><button id="next" aria-label="Next pair">→</button></nav>
<p id="note"></p>
<div id="charts" aria-live="polite"></div>
<p class="info">All positions are relative to each guest’s own start marker. The dashed line is the requested one second. The red band begins 40 ms later. The green bar runs from the final arm to the KVM callback. A dot denotes the guest’s reported excess delay added to one second. The table shows every matched programming event through that final arm.</p>
<p class="info">The LAPIC is shared by many guest timers. A similar target cannot identify the guest callback. “Replaced” means another deadline was programmed before the old one expired. “Expired + IRQ” means a host expiration and a local interrupt preceded the next arm. Unresolved windows have no inferred event chain.</p>
<script>
const pairs=DATA_HERE;
const byId=id=>document.getElementById(id);
const el=(tag,parent,txt)=>{const item=document.createElement(tag);parent.appendChild(item);if(txt!==undefined)item.textContent=txt;return item};
const fmt=n=>(Number(n)/1e6).toFixed(3);
const pick=byId('pair');
pairs.forEach(([a,b],i)=>{
 const name=(a.batch==='live'?'Fresh':'Historical')+' · Pair '+a.pair+' · '+a.clock+' '+a.mode;
 el('option',pick,name+' · '+fmt(a.guest_late_ns)+' vs '+fmt(b.guest_late_ns)+' ms').value=i;
});
function chart(c,index,parent){
 const card=el('article',parent);
 el('h2',card,(index?'Custom':'Stock')+' · '+fmt(c.guest_late_ns)+' ms late · '+(c.missed==='True'?'Miss':'Pass'));
 const status='Host rate '+Number(c.rate_ms_per_s).toFixed(3)+' ms per raw second · '+(c.external==='corroborated'?'Host supports verdict':'Host interval inconclusive');
 el('div',card,status).className='info';
 if(c.status!=='linked'){el('p',card,'No unique chain. Trace status '+c.status+'.');return}
 const box=el('div',card);box.className='grid';
 const ns='http://www.w3.org/2000/svg';
 function draw(tag,attrs,parent,txt){const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);if(txt!==undefined)n.textContent=txt;parent.appendChild(n);return n}
 const svg=draw('svg',{viewBox:'0 0 990 125',role:'img','aria-label':'Elapsed raw milliseconds with timer writes and final countdown'},box);
 const x=ms=>25+ms*0.84;
 draw('rect',{x:x(1040),y:25,width:0.84*80,height:63,fill:'#fae0da'},svg);
 for(const t of [0,200,400,600,800,1000,1100]){
  draw('line',{x1:x(t),x2:x(t),y1:20,y2:92,stroke:t===1000?'#233f55':'#d0dce4','stroke-dasharray':'4 4'},svg);
  draw('text',{x:x(t),y:111,'font-size':14,'text-anchor':'middle',fill:'#4e6978'},svg,t);
 }
 draw('line',{x1:x(0),x2:x(1120),y1:68,y2:68,stroke:'#c5d4dd','stroke-width':5},svg);
 draw('line',{x1:x(c.final_arm_from_S_ns/1e6),x2:x((c.fire_raw_ns-c.start_raw_ns)/1e6),y1:68,y2:68,stroke:'#087963','stroke-width':9},svg);
 for(const e of c.events){
  const pos=x(e.from_marker_ns/1e6),near=e.near_final==='True';
  const mark=draw('line',{x1:pos,x2:pos,y1:near?18:37,y2:60,stroke:near?'#087963':'#3d65a6','stroke-width':near?4:2},svg);
  draw('title',{},mark,'#'+e.ordinal+' at '+fmt(e.from_marker_ns)+' ms');
 }
 draw('circle',{cx:x(1000+c.guest_late_ns/1e6),cy:68,r:6,fill:'#152c37'},svg);
 el('p',card,'vCPU '+c.vcpu+' · '+c.writes+' writes · '+c.replacements+' replacements · '+c.expired_irq+' earlier expirations with IRQ');
 el('div',card,'First write near target at '+fmt(c.first_near_from_S_ns)+' ms. Final countdown '+fmt(c.final_mono_ns)+' ms. Estimated clock effect '+fmt(c.stretch_est_ns)+' ms.').className='info';
 const det=el('details',card);el('summary',det,'Show individual writes and expirations (ms)');
 const scroll=el('div',det);scroll.className='grid';
 const tab=el('table',scroll),head=el('tr',el('thead',tab));
 for(const label of ['#','Arm','Countdown','Callback','IRQ','TSC deadline','Event'])el('th',head,label);
 const body=el('tbody',tab);
 for(const e of c.events){
  const tr=el('tr',body);if(e.near_final==='True')tr.className='near';
  const at=n=>n?fmt(n-c.start_raw_ns):'–';
  for(const val of [e.ordinal,fmt(e.from_marker_ns),fmt(e.countdown_ns),at(e.callback_raw_ns),at(e.irq_raw_ns),e.tsc_deadline,({expired_irq:'Expired + IRQ',replaced:'Replaced',final:'Final'})[e.outcome]])el('td',tr,val);
 }
}
function show(){
 const group=pairs[Number(pick.value)];
 byId('note').textContent=group[0].batch==='live'?'Fresh four-marker capture. The host clock slowed less than in the historical study.':'Historical two-marker capture. The host can confirm passes. A guest miss has no independent lower bound here.';
 const parent=byId('charts');parent.replaceChildren();group.forEach((c,i)=>chart(c,i,parent));
}
pick.onchange=show;
byId('back').onclick=()=>{pick.value=(Number(pick.value)+pairs.length-1)%pairs.length;show()};
byId('next').onclick=()=>{pick.value=(Number(pick.value)+1)%pairs.length;show()};
pick.value=Math.max(0,pairs.findIndex(([a])=>a.case==='archive/01/baseline/02'));show();
</script></html>
"""


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tables", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    text = render(args.tables)
    with args.output.open("x", encoding="utf-8", newline="\n") as f:
        f.write(text)
