#!/usr/bin/env python3
"""
basin_report.py — renders the self-contained HTML survey page for a basin.

The CSS and the chart/overlay JavaScript are lifted verbatim from the original
Rio Piracanga page so every basin you run comes out in the same visual language.
Only the content is data-driven.

Used automatically by basin_pipeline.py. To re-render an existing run:
    python basin_report.py out/rio_piracanga.json
"""

from __future__ import annotations

import base64
import json
import os
import sys

CSS = r'''
:root{
  --bg:#F2F3EF; --surface:#FAFBF8; --surface-2:#E9ECE6; --sunk:#E3E8E1;
  --text:#16211E; --text-2:#4A5751; --text-3:#78857E; --rule:#D2DAD3;
  --accent:#145145; --accent-2:#2E7D6B; --signal:#A8452C;
  --conf-low:#7FB8A8; --conf-mod:#3D8272; --conf-high:#145145;
  --divide:#4A5751; --shadow:0 1px 2px rgba(20,50,45,.06),0 8px 28px rgba(20,50,45,.07);
  --font-display:"Iowan Old Style","Palatino Linotype",Palatino,"Book Antiqua",Georgia,serif;
  --font-body:"Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif;
  --font-mono:"Cascadia Mono",Consolas,"SF Mono",ui-monospace,Menlo,monospace;
}
@media (prefers-color-scheme:dark){:root{
  --bg:#0E1614; --surface:#16211E; --surface-2:#1E2C28; --sunk:#111A18;
  --text:#E9EFEA; --text-2:#A9B7B0; --text-3:#7B8A84; --rule:#2A3A35;
  --accent:#7FC4AE; --accent-2:#5AA894; --signal:#E58063;
  --conf-low:#2E7D6B; --conf-mod:#5AA894; --conf-high:#BFE0D5;
  --divide:#C3CFC9; --shadow:0 1px 2px rgba(0,0,0,.4),0 10px 34px rgba(0,0,0,.45);
}}
:root[data-theme="dark"]{
  --bg:#0E1614; --surface:#16211E; --surface-2:#1E2C28; --sunk:#111A18;
  --text:#E9EFEA; --text-2:#A9B7B0; --text-3:#7B8A84; --rule:#2A3A35;
  --accent:#7FC4AE; --accent-2:#5AA894; --signal:#E58063;
  --conf-low:#2E7D6B; --conf-mod:#5AA894; --conf-high:#BFE0D5;
  --divide:#C3CFC9; --shadow:0 1px 2px rgba(0,0,0,.4),0 10px 34px rgba(0,0,0,.45);
}
:root[data-theme="light"]{
  --bg:#F2F3EF; --surface:#FAFBF8; --surface-2:#E9ECE6; --sunk:#E3E8E1;
  --text:#16211E; --text-2:#4A5751; --text-3:#78857E; --rule:#D2DAD3;
  --accent:#145145; --accent-2:#2E7D6B; --signal:#A8452C;
  --conf-low:#7FB8A8; --conf-mod:#3D8272; --conf-high:#145145;
  --divide:#4A5751; --shadow:0 1px 2px rgba(20,50,45,.06),0 8px 28px rgba(20,50,45,.07);
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font-family:var(--font-body);
  font-size:16px;line-height:1.6;-webkit-font-smoothing:antialiased}
.wrap{max-width:1140px;margin:0 auto;padding:0 24px}
h1,h2,h3{font-family:var(--font-display);font-weight:600;text-wrap:balance;margin:0}
h1{font-size:clamp(2.4rem,6vw,4rem);line-height:1.02;letter-spacing:-.02em}
h2{font-size:clamp(1.4rem,3vw,1.9rem);letter-spacing:-.01em;line-height:1.15}
h3{font-size:1.06rem;letter-spacing:-.005em}
p{margin:0 0 1em}
.lede{font-size:1.12rem;color:var(--text-2);max-width:64ch}
.eyebrow{font-family:var(--font-mono);font-size:.7rem;letter-spacing:.16em;
  text-transform:uppercase;color:var(--text-3)}
.mono{font-family:var(--font-mono);font-variant-numeric:tabular-nums}
.num{font-variant-numeric:tabular-nums}

/* ---- title block ---- */
header{border-bottom:1px solid var(--rule);padding:56px 0 0;background:var(--surface)}
.titlegrid{display:grid;grid-template-columns:1fr;gap:28px}
@media(min-width:900px){.titlegrid{grid-template-columns:1.5fr 1fr;gap:56px;align-items:end}}
.metablock{border-left:2px solid var(--accent);padding-left:18px;
  display:grid;grid-template-columns:auto 1fr;gap:4px 18px;font-size:.82rem}
.metablock dt{font-family:var(--font-mono);font-size:.68rem;letter-spacing:.11em;
  text-transform:uppercase;color:var(--text-3);padding-top:3px}
.metablock dd{margin:0;color:var(--text-2)}
.sheetrule{margin-top:40px;display:flex;gap:0;height:8px;border-radius:2px;overflow:hidden}
.sheetrule i{flex:1}

/* ---- status callout ---- */
.status{margin:32px 0 0;background:var(--surface-2);border:1px solid var(--rule);
  border-left:3px solid var(--signal);border-radius:3px;padding:18px 22px}
.status .tag{display:inline-flex;align-items:center;gap:7px;font-family:var(--font-mono);
  font-size:.68rem;letter-spacing:.13em;text-transform:uppercase;color:var(--signal);
  font-weight:700;margin-bottom:6px}
.status p{margin:0;font-size:.93rem;color:var(--text-2);max-width:none}

section{padding:64px 0;border-bottom:1px solid var(--rule)}
.sechead{margin-bottom:28px}
.sechead p{margin:10px 0 0;color:var(--text-2);max-width:64ch}

/* ---- map ---- */
.mapshell{background:var(--surface);border:1px solid var(--rule);border-radius:4px;
  box-shadow:var(--shadow);overflow:hidden}
.maptools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:12px 16px;
  border-bottom:1px solid var(--rule);background:var(--surface-2)}
.maptools .spacer{flex:1}
button.tool{font-family:var(--font-mono);font-size:.7rem;letter-spacing:.09em;
  text-transform:uppercase;padding:7px 13px;border:1px solid var(--rule);
  background:var(--surface);color:var(--text-2);border-radius:3px;cursor:pointer;
  transition:background .15s,color .15s,border-color .15s}
button.tool:hover{border-color:var(--accent-2);color:var(--text)}
button.tool[aria-pressed="true"]{background:var(--accent);color:var(--surface);
  border-color:var(--accent)}
:root[data-theme="dark"] button.tool[aria-pressed="true"]{color:#0E1614}
@media(prefers-color-scheme:dark){:root:not([data-theme="light"]) button.tool[aria-pressed="true"]{color:#0E1614}}
button.tool:focus-visible,a:focus-visible{outline:2px solid var(--accent-2);outline-offset:2px}
.mapstage{position:relative;background:var(--sunk)}
.mapstage img{display:block;width:100%;height:auto}
.mapstage img.hidden{display:none}
.mapstage svg.ov{position:absolute;inset:0;width:100%;height:100%}
.summit{cursor:pointer}
.summit circle.hit{fill:transparent}
.legend{display:grid;gap:18px;padding:16px;border-top:1px solid var(--rule);
  background:var(--surface);grid-template-columns:1fr}
@media(min-width:760px){.legend{grid-template-columns:1.3fr 1fr 1fr}}
.legend h4{margin:0 0 8px;font-family:var(--font-mono);font-size:.66rem;
  letter-spacing:.13em;text-transform:uppercase;color:var(--text-3);font-weight:600}
.ramp{display:flex;height:12px;border-radius:2px;overflow:hidden;border:1px solid var(--rule)}
.ramp i{flex:1}
.ramplabels{display:flex;justify-content:space-between;font-family:var(--font-mono);
  font-size:.7rem;color:var(--text-3);margin-top:5px}
.keyrow{display:flex;align-items:center;gap:9px;font-size:.82rem;color:var(--text-2);
  margin-bottom:6px}
.keyrow .sw{width:26px;height:0;border-top-width:3px;border-top-style:solid;flex:none}
.keyrow .dot{width:11px;height:11px;border-radius:50%;flex:none;border:1.5px solid var(--surface)}

/* ---- stats ---- */
.stats{display:grid;gap:1px;background:var(--rule);border:1px solid var(--rule);
  border-radius:4px;overflow:hidden;grid-template-columns:repeat(2,1fr)}
@media(min-width:760px){.stats{grid-template-columns:repeat(3,1fr)}}
@media(min-width:1000px){.stats{grid-template-columns:repeat(6,1fr)}}
.stat{background:var(--surface);padding:18px 16px}
.stat .k{font-family:var(--font-mono);font-size:.63rem;letter-spacing:.11em;
  text-transform:uppercase;color:var(--text-3);display:block;margin-bottom:7px;
  min-height:2.1em}
.stat .v{font-family:var(--font-display);font-size:1.72rem;line-height:1;
  font-variant-numeric:tabular-nums;color:var(--text)}
.stat .u{font-size:.74rem;color:var(--text-3);margin-left:3px;font-family:var(--font-body)}

/* ---- charts ---- */
.chart{background:var(--surface);border:1px solid var(--rule);border-radius:4px;
  padding:20px;position:relative}
.chart h3{margin-bottom:3px}
.chart .sub{font-size:.83rem;color:var(--text-3);margin-bottom:16px}
.chart svg{display:block;width:100%;height:auto;overflow:visible}
.grid line{stroke:var(--rule);stroke-width:1}
.axis text{font-family:var(--font-mono);font-size:10px;fill:var(--text-3)}
.axis line{stroke:var(--rule)}
.tip{position:absolute;pointer-events:none;background:var(--text);color:var(--bg);
  padding:8px 11px;border-radius:3px;font-family:var(--font-mono);font-size:.72rem;
  line-height:1.55;opacity:0;transition:opacity .12s;z-index:9;white-space:nowrap;
  box-shadow:0 4px 18px rgba(0,0,0,.28)}
.tip.on{opacity:1}
.two{display:grid;gap:20px;grid-template-columns:1fr}
@media(min-width:900px){.two{grid-template-columns:1.55fr 1fr}}

/* ---- tables ---- */
.tablewrap{overflow-x:auto;border:1px solid var(--rule);border-radius:4px;
  background:var(--surface)}
table{border-collapse:collapse;width:100%;font-size:.85rem}
caption{text-align:left;padding:14px 16px;color:var(--text-3);font-size:.8rem;
  border-bottom:1px solid var(--rule)}
th,td{padding:9px 14px;text-align:left;border-bottom:1px solid var(--rule);
  white-space:nowrap}
thead th{background:var(--accent);color:var(--surface);font-family:var(--font-mono);
  font-size:.66rem;letter-spacing:.09em;text-transform:uppercase;font-weight:600;
  position:sticky;top:0}
:root[data-theme="dark"] thead th{color:#0E1614}
@media(prefers-color-scheme:dark){:root:not([data-theme="light"]) thead th{color:#0E1614}}
tbody tr:nth-child(even){background:var(--surface-2)}
tbody tr:last-child td{border-bottom:none}
td.n{font-family:var(--font-mono);font-variant-numeric:tabular-nums}

/* ---- method ---- */
.notes{display:grid;gap:0;border:1px solid var(--rule);border-radius:4px;
  overflow:hidden;background:var(--surface)}
.note{display:grid;grid-template-columns:1fr;gap:4px;padding:16px 18px;
  border-bottom:1px solid var(--rule)}
@media(min-width:760px){.note{grid-template-columns:200px 1fr;gap:24px}}
.note:last-child{border-bottom:none}
.note dt{font-family:var(--font-mono);font-size:.7rem;letter-spacing:.09em;
  text-transform:uppercase;color:var(--text-3);padding-top:3px}
.note dd{margin:0;color:var(--text-2);font-size:.91rem}
.files{display:grid;gap:10px;grid-template-columns:1fr}
@media(min-width:700px){.files{grid-template-columns:repeat(2,1fr)}}
.file{display:flex;gap:14px;align-items:flex-start;padding:16px 18px;
  border:1px solid var(--rule);border-radius:4px;background:var(--surface)}
.file .ext{font-family:var(--font-mono);font-size:.62rem;letter-spacing:.09em;
  padding:4px 7px;border-radius:2px;background:var(--accent);color:var(--surface);
  flex:none;margin-top:2px}
:root[data-theme="dark"] .file .ext{color:#0E1614}
.file b{display:block;font-weight:600;font-size:.93rem}
.file span{font-size:.82rem;color:var(--text-3)}
footer{padding:44px 0 64px;color:var(--text-3);font-size:.82rem}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
'''

JS_CORE = r'''
const D = __DATA__;;
const $ = s => document.querySelector(s);
document.getElementById('imgCut').src = "data:image/png;base64,__IMG_CUT__";
document.getElementById('imgCtx').src = "data:image/png;base64,__IMG_CTX__";

/* ---------- title-block rule uses the map's own ramp ---------- */
$('#sheetrule').innerHTML = D.ramp.map(c=>`<i style="background:${c}"></i>`).join('');
$('#hyporamp').innerHTML  = D.ramp.map(c=>`<i style="background:${c}"></i>`).join('');
$('#rampmax').textContent = D.vmax.toFixed(0) + ' m';
$('#outletcoord').textContent =
  `${Math.abs(D.outlet.lat).toFixed(5)}°S  ${Math.abs(D.outlet.lon).toFixed(5)}°W`;

/* ---------- theme ---------- */
$('#btnTheme').addEventListener('click', ()=>{
  const cur = document.documentElement.getAttribute('data-theme');
  const dark = cur ? cur==='dark'
    : matchMedia('(prefers-color-scheme: dark)').matches;
  document.documentElement.setAttribute('data-theme', dark ? 'light' : 'dark');
  drawProfile(); drawHypso();
});

/* ---------- map ---------- */
const ext = D.ext, VW = 1000, VH = 1000*(ext.lat_n-ext.lat_s)/(ext.lon_e-ext.lon_w);
const px = lon => (lon-ext.lon_w)/(ext.lon_e-ext.lon_w)*VW;
const py = lat => (ext.lat_n-lat)/(ext.lat_n-ext.lat_s)*VH;
const ov = $('#ov');
ov.setAttribute('viewBox', `0 0 ${VW} ${VH}`);

function drawOverlay(){
  const km = 2, dlon = km/(111.320*Math.cos(-14.22*Math.PI/180));
  const barW = dlon/(ext.lon_e-ext.lon_w)*VW;
  let s = '';
  // scale bar + north arrow, bottom-left
  const bx = 26, by = VH-34;
  s += `<g font-family="Consolas,monospace" font-size="13" fill="var(--text-2)">
    <rect x="${bx}" y="${by}" width="${barW}" height="5" fill="var(--text-2)" rx="1"/>
    <rect x="${bx}" y="${by}" width="${barW/2}" height="5" fill="var(--surface)" rx="1"/>
    <rect x="${bx}" y="${by}" width="${barW}" height="5" fill="none"
          stroke="var(--text-2)" stroke-width="1.2" rx="1"/>
    <text x="${bx}" y="${by-8}">0</text>
    <text x="${bx+barW}" y="${by-8}" text-anchor="middle">${km} km</text>
    <g transform="translate(${bx+barW+52},${by+4})">
      <path d="M0,-30 L7,0 L0,-7 L-7,0 Z" fill="var(--text-2)"/>
      <text x="0" y="14" text-anchor="middle">N</text>
    </g></g>`;
  if (showSummits){
    for (const s2 of D.summits){
      const x = px(s2.lon), y = py(s2.lat);
      s += `<g class="summit" data-i="${s2.rank}">
        <path d="M${x},${y-9} L${x+8},${y+5} L${x-8},${y+5} Z"
              fill="#D9482B" stroke="#F7F2E6" stroke-width="1.6"/>
        <circle class="hit" cx="${x}" cy="${y}" r="17"/></g>`;
    }
  }
  const o = D.outlet;
  s += `<circle cx="${px(o.lon)}" cy="${py(o.lat)}" r="8" fill="#F2C14E"
        stroke="#22110a" stroke-width="2"/>`;
  ov.innerHTML = s;
  ov.querySelectorAll('.summit').forEach(g=>{
    g.addEventListener('mouseenter', e=>{
      const s2 = D.summits[+g.dataset.i - 1];
      showTip($('#maptip'), $('#stage'), e,
        `#${s2.rank} &middot; ${s2.elev.toFixed(0)} m<br>`+
        `${Math.abs(s2.lat).toFixed(5)}°S ${Math.abs(s2.lon).toFixed(5)}°W<br>`+
        `UTM 24S ${s2.e.toFixed(0)} E ${s2.n.toFixed(0)} N`);
    });
    g.addEventListener('mousemove', e=>moveTip($('#maptip'), $('#stage'), e));
    g.addEventListener('mouseleave', ()=>$('#maptip').classList.remove('on'));
  });
}
function showTip(tip, host, e, html){ tip.innerHTML = html; tip.classList.add('on'); moveTip(tip,host,e); }
function moveTip(tip, host, e){
  const r = host.getBoundingClientRect();
  let x = e.clientX-r.left+14, y = e.clientY-r.top+14;
  if (x+tip.offsetWidth > r.width-8) x = e.clientX-r.left-tip.offsetWidth-14;
  if (y+tip.offsetHeight > r.height-8) y = e.clientY-r.top-tip.offsetHeight-14;
  tip.style.left = x+'px'; tip.style.top = y+'px';
}
let showSummits = true;
$('#btnSummits').addEventListener('click', ()=>{
  showSummits = !showSummits;
  $('#btnSummits').setAttribute('aria-pressed', showSummits);
  drawOverlay();
});
function setView(cut){
  $('#imgCut').classList.toggle('hidden', !cut);
  $('#imgCtx').classList.toggle('hidden', cut);
  $('#btnCut').setAttribute('aria-pressed', cut);
  $('#btnCtx').setAttribute('aria-pressed', !cut);
}
$('#btnCut').addEventListener('click', ()=>setView(true));
$('#btnCtx').addEventListener('click', ()=>setView(false));
drawOverlay();

/* ---------- stats ---------- */
const m = D.m;
const STATS = [
  ['Basin area', m.area_km2.toFixed(1), 'km²'],
  ['Divide + shore length', m.perimeter_km.toFixed(1), 'km'],
  ['Longest flow path', m.longest_flow_path_km.toFixed(1), 'km'],
  ['Highest point on divide', m.divide_elev_max.toFixed(0), 'm'],
  ['Total relief', m.relief_m.toFixed(0), 'm'],
  ['Drainage density', m.drainage_density_km_per_km2.toFixed(2), 'km/km²'],
];
$('#stats').innerHTML = STATS.map(([k,v,u])=>
  `<div class="stat"><span class="k">${k}</span><span class="v">${v}<span class="u">${u}</span></span></div>`).join('');

/* ---------- summit table ---------- */
$('#summitrows').innerHTML = D.summits.map(s=>
  `<tr><td class="n">${s.rank}</td><td class="n">${s.elev.toFixed(0)} m</td>
   <td class="n">${s.lat.toFixed(5)}</td><td class="n">${s.lon.toFixed(5)}</td>
   <td class="n">${s.e.toFixed(0)}</td><td class="n">${s.n.toFixed(0)}</td>
   <td class="n">${s.d.toFixed(1)} km</td></tr>`).join('');

/* ---------- charts ---------- */
const cssv = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const CONF_VAR = {0:'--conf-low',1:'--conf-mod',2:'--conf-high','-1':'--text-3'};
const CONF_NAME = {0:'low',1:'moderate',2:'high','-1':'shoreline'};

function drawProfile(){
  const svg = $('#profile'), W=720, H=300, L=44, R=10, T=12, B=52;
  const pw = W-L-R, ph = H-T-B;
  const xs = D.prof.map(p=>p[0]), ys = D.prof.map(p=>p[1]);
  const xmax = Math.max(...xs), ymax = Math.ceil(Math.max(...ys)/25)*25;
  const X = v => L + v/xmax*pw, Y = v => T + ph - v/ymax*ph;
  let s = '<g class="grid">';
  for(let e=0;e<=ymax;e+=25) s += `<line x1="${L}" y1="${Y(e)}" x2="${W-R}" y2="${Y(e)}"/>`;
  s += '</g><g class="axis">';
  for(let e=0;e<=ymax;e+=25) s += `<text x="${L-8}" y="${Y(e)+3.5}" text-anchor="end">${e}</text>`;
  for(let d=0;d<=xmax;d+=10) s += `<text x="${X(d)}" y="${T+ph+16}" text-anchor="middle">${d}</text>`;
  s += `<text x="${L}" y="${T-2}" fill="var(--text-3)">metres</text>`;
  s += `<text x="${W-R}" y="${T+ph+16}" text-anchor="end">km along edge</text></g>`;
  const line = D.prof.map((p,i)=>`${i?'L':'M'}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join('');
  s += `<path d="${line}L${X(xmax)},${Y(0)}L${X(0)},${Y(0)}Z" fill="${cssv('--accent')}" opacity=".13"/>`;
  s += `<path d="${line}" fill="none" stroke="${cssv('--accent')}" stroke-width="2"
        stroke-linejoin="round" stroke-linecap="round"/>`;
  // confidence strip
  const sy = T+ph+24;
  for(const [a,b,c] of D.runs){
    s += `<rect x="${X(a)}" y="${sy}" width="${Math.max(X(b)-X(a),0.7)}" height="9"
          fill="${cssv(CONF_VAR[c])}" ${c===0?'opacity=".85"':''}/>`;
  }
  s += `<text class="axis" x="${L}" y="${sy+22}" font-family="Consolas,monospace"
        font-size="10" fill="var(--text-3)">divide confidence along the edge</text>`;
  s += `<line id="cross" x1="0" y1="${T}" x2="0" y2="${T+ph}" stroke="${cssv('--text-3')}"
        stroke-width="1" stroke-dasharray="3 3" opacity="0"/>`;
  s += `<circle id="dot" r="4.5" fill="${cssv('--accent')}" stroke="${cssv('--surface')}"
        stroke-width="2" opacity="0"/>`;
  svg.innerHTML = s;

  svg.onmousemove = e=>{
    const r = svg.getBoundingClientRect();
    const vx = (e.clientX-r.left)/r.width*W;
    const d = Math.min(Math.max((vx-L)/pw*xmax,0),xmax);
    let lo=0, hi=D.prof.length-1;
    while(hi-lo>1){ const mid=(lo+hi)>>1; (D.prof[mid][0]<d)?lo=mid:hi=mid; }
    const p = D.prof[lo];
    svg.querySelector('#cross').setAttribute('x1',X(p[0]));
    svg.querySelector('#cross').setAttribute('x2',X(p[0]));
    svg.querySelector('#cross').setAttribute('opacity','1');
    const dot = svg.querySelector('#dot');
    dot.setAttribute('cx',X(p[0])); dot.setAttribute('cy',Y(p[1])); dot.setAttribute('opacity','1');
    showTip($('#proftip'), svg.parentElement, e,
      `${p[1].toFixed(0)} m &middot; ${p[0].toFixed(2)} km along<br>`+
      `${Math.abs(p[2]).toFixed(5)}°S ${Math.abs(p[3]).toFixed(5)}°W<br>`+
      `confidence: ${CONF_NAME[p[4]]}`);
  };
  svg.onmouseleave = ()=>{
    $('#proftip').classList.remove('on');
    svg.querySelector('#cross').setAttribute('opacity','0');
    svg.querySelector('#dot').setAttribute('opacity','0');
  };
}

function drawHypso(){
  const svg = $('#hypso'), W=380, H=300, L=44, R=12, T=12, B=44;
  const pw=W-L-R, ph=H-T-B;
  const ymax = Math.ceil(D.m.elev_max/25)*25;
  const X = f => L + f*pw, Y = v => T + ph - v/ymax*ph;
  let s = '<g class="grid">';
  for(let e=0;e<=ymax;e+=25) s += `<line x1="${L}" y1="${Y(e)}" x2="${W-R}" y2="${Y(e)}"/>`;
  s += '</g><g class="axis">';
  for(let e=0;e<=ymax;e+=25) s += `<text x="${L-8}" y="${Y(e)+3.5}" text-anchor="end">${e}</text>`;
  for(const f of [0,.25,.5,.75,1]) s += `<text x="${X(f)}" y="${T+ph+16}" text-anchor="middle">${(f*100)|0}%</text>`;
  s += `<text x="${L}" y="${T-2}" fill="var(--text-3)">metres</text>`;
  s += `<text x="${W-R}" y="${T+ph+32}" text-anchor="end">basin area above</text></g>`;
  const pts = D.hypso.map((p,i)=>`${i?'L':'M'}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join('');
  s += `<path d="${pts}L${X(0)},${Y(0)}Z" fill="${cssv('--accent')}" opacity=".13"/>`;
  s += `<path d="${pts}" fill="none" stroke="${cssv('--accent')}" stroke-width="2"
        stroke-linejoin="round"/>`;
  s += `<circle id="hdot" r="4.5" fill="${cssv('--accent')}" stroke="${cssv('--surface')}"
        stroke-width="2" opacity="0"/>`;
  svg.innerHTML = s;
  svg.onmousemove = e=>{
    const r = svg.getBoundingClientRect();
    const vy = (e.clientY-r.top)/r.height*H;
    const el = Math.min(Math.max((T+ph-vy)/ph*ymax,0),ymax);
    let best = D.hypso[0], bd = 1e9;
    for(const p of D.hypso){ const d=Math.abs(p[1]-el); if(d<bd){bd=d;best=p;} }
    const dot = svg.querySelector('#hdot');
    dot.setAttribute('cx',X(best[0])); dot.setAttribute('cy',Y(best[1]));
    dot.setAttribute('opacity','1');
    showTip($('#hypsotip'), svg.parentElement, e,
      `above ${best[1].toFixed(0)} m<br>${(best[0]*100).toFixed(1)}% of basin<br>`+
      `${(best[0]*D.m.area_km2).toFixed(2)} km²`);
  };
  svg.onmouseleave = ()=>{
    $('#hypsotip').classList.remove('on');
    svg.querySelector('#hdot').setAttribute('opacity','0');
  };
}
drawProfile(); drawHypso();
addEventListener('resize', ()=>{drawProfile();drawHypso();});

'''


HTML_SHELL = """<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name} &mdash; Drainage Basin Survey</title>
<style>{css}</style>

<header>
  <div class="wrap">
    <div class="titlegrid">
      <div>
        <div class="eyebrow">Drainage basin delineation &middot; Candidate output</div>
        <h1>{name}</h1>
        <p class="lede" style="margin-top:14px">{lede}</p>
      </div>
      <dl class="metablock">
        <dt>Location</dt><dd>{location}</dd>
        <dt>Elevation</dt><dd>Copernicus GLO-30 (30&nbsp;m surface model)</dd>
        <dt>Cross-check</dt><dd>{crosscheck}</dd>
        <dt>Datum</dt><dd>WGS84 / SIRGAS 2000 &middot; UTM {utmzone}</dd>
        <dt>Outlet</dt><dd class="mono" id="outletcoord"></dd>
      </dl>
    </div>
    <div class="sheetrule" id="sheetrule"></div>
    <div class="status">
      <div class="tag">&#9679; {statustag}</div>
      <p>{statustext}</p>
    </div>
  </div>
</header>

<section>
  <div class="wrap">
    <div class="sechead">
      <h2>The basin, cut along its divide</h2>
      <p>Elevation is shaded from estuarine green at sea level to umber on the ridges.
      The pale line tracing the edge is the divide itself. Hover any summit marker for
      its coordinates.</p>
    </div>
    <div class="mapshell">
      <div class="maptools">
        <button class="tool" id="btnCut" aria-pressed="true">Cut</button>
        <button class="tool" id="btnCtx" aria-pressed="false">In context</button>
        <span class="spacer"></span>
        <button class="tool" id="btnSummits" aria-pressed="true">Summits</button>
        <button class="tool" id="btnTheme">Theme</button>
      </div>
      <div class="mapstage" id="stage">
        <img id="imgCut" alt="{name} basin in hypsometric tint, cut along its drainage divide">
        <img id="imgCtx" class="hidden" alt="The same basin against a hillshade of the surrounding terrain">
        <svg class="ov" id="ov" preserveAspectRatio="none" aria-hidden="true"></svg>
        <div class="tip" id="maptip"></div>
      </div>
      <div class="legend">
        <div>
          <h4>Elevation</h4>
          <div class="ramp" id="hyporamp"></div>
          <div class="ramplabels"><span>0 m</span><span id="rampmax"></span></div>
        </div>
        <div>
          <h4>Divide confidence</h4>
          <div class="keyrow"><i class="sw" style="border-color:var(--conf-high)"></i>High &mdash; local relief &ge; {conf_high:.0f} m</div>
          <div class="keyrow"><i class="sw" style="border-color:var(--conf-mod)"></i>Moderate &mdash; {conf_low:.0f}&ndash;{conf_high:.0f} m</div>
          <div class="keyrow"><i class="sw" style="border-color:var(--conf-low);border-top-style:dashed"></i>Low &mdash; under {conf_low:.0f} m</div>
        </div>
        <div>
          <h4>Features</h4>
          <div class="keyrow"><i class="dot" style="background:#D9482B"></i>Divide summit</div>
          <div class="keyrow"><i class="dot" style="background:#F2C14E"></i>Outlet</div>
        </div>
      </div>
    </div>
  </div>
</section>

<section>
  <div class="wrap">
    <div class="sechead"><h2>Measurements</h2></div>
    <div class="stats" id="stats"></div>
  </div>
</section>

<section>
  <div class="wrap">
    <div class="sechead">
      <h2>Elevation around the edge</h2>
      <p>Walking the basin boundary from the outlet. The band beneath the axis records
      how well the terrain constrains the divide at each point &mdash; where the ground
      is nearly level, no 30&nbsp;m elevation model can say where the line runs.</p>
    </div>
    <div class="two">
      <div class="chart">
        <h3>Divide profile</h3>
        <div class="sub">Elevation against distance along the basin edge</div>
        <svg id="profile" viewBox="0 0 720 300" role="img"
             aria-label="Elevation profile around the basin edge"></svg>
        <div class="tip" id="proftip"></div>
      </div>
      <div class="chart">
        <h3>Hypsometric curve</h3>
        <div class="sub">Share of the basin lying above each elevation</div>
        <svg id="hypso" viewBox="0 0 380 300" role="img"
             aria-label="Hypsometric curve"></svg>
        <div class="tip" id="hypsotip"></div>
      </div>
    </div>
  </div>
</section>

<section>
  <div class="wrap">
    <div class="sechead">
      <h2>High points on the divide</h2>
      <p>Local maxima along the boundary with at least {prominence:.0f}&nbsp;m of
      topographic prominence, ordered by elevation.</p>
    </div>
    <div class="tablewrap">
      <table>
        <caption>Coordinates are WGS84 decimal degrees and SIRGAS 2000 / UTM zone {utmzone} (EPSG:{epsg}).</caption>
        <thead><tr>
          <th>#</th><th>Elevation</th><th>Latitude</th><th>Longitude</th>
          <th>UTM E</th><th>UTM N</th><th>Along edge</th>
        </tr></thead>
        <tbody id="summitrows"></tbody>
      </table>
    </div>
  </div>
</section>

<section>
  <div class="wrap">
    <div class="sechead"><h2>How far to trust the boundary</h2></div>
    <div class="two" style="grid-template-columns:1fr">
      <dl class="notes" id="confnotes"></dl>
    </div>
  </div>
</section>

<section>
  <div class="wrap">
    <div class="sechead"><h2>Method and provenance</h2></div>
    <dl class="notes" id="methodnotes"></dl>
  </div>
</section>

<section style="border-bottom:none">
  <div class="wrap">
    <div class="sechead"><h2>Files</h2>
      <p>Written alongside this page in the same folder.</p></div>
    <div class="files" id="files"></div>
  </div>
</section>

<footer><div class="wrap">
  Derived from Copernicus GLO-30 (&copy; DLR e.V. 2010&ndash;2014 / Airbus DS GmbH 2019,
  provided under COPERNICUS by the European Union and ESA), NASA SRTM, and
  OpenStreetMap data (&copy; OpenStreetMap contributors, ODbL).
  Generated by basin_pipeline.py on {date}.
</div></footer>

<script>{js}</script>
</html>
"""


# Elevation ramp, estuarine green -> umber. Matches the PNG renderer.
RAMP = ["#1E5A4A", "#337054", "#4E8C5E", "#6F9A5D", "#9BA85C",
        "#B9A85D", "#C9A15A", "#B8834A", "#8A5A33"]


def _b64(path):
    if path and os.path.exists(path):
        with open(path, "rb") as f:
            return base64.b64encode(f.read()).decode()
    return ""


def _utm_label(epsg):
    """31984 -> '24S'. 31972 -> '22N'. Anything else -> the raw code."""
    e = int(epsg)
    if 31977 <= e <= 31985:
        return f"{e - 31960}S"
    if 31968 <= e <= 31972:
        return f"{e - 31950}N"
    if 32700 <= e < 32800:
        return f"{e - 32700}S"
    if 32600 <= e < 32700:
        return f"{e - 32600}N"
    return str(e)


def build(result: dict, outdir: str, cut_png=None, ctx_png=None,
          location=None, lede=None, conf_low=8.0, conf_high=20.0,
          prominence=12.0):
    import datetime

    m = result["metrics"]
    name = result["name"]
    epsg = int(m.get("epsg_utm", 4326))

    # runs: compress the per-vertex confidence into (start_km, end_km, class)
    prof = result["profile"]
    runs = []
    if prof:
        start, cls = prof[0][0], prof[0][4]
        for p in prof[1:]:
            if p[4] != cls:
                runs.append([start, p[0], cls])
                start, cls = p[0], p[4]
        runs.append([start, prof[-1][0], cls])

    D = {
        "m": m,
        "prof": prof,
        "runs": runs,
        "summits": result["summits"],
        "hypso": result["hypso"],
        "outlet": result["outlet"],
        "head": [m.get("headwater_lat"), m.get("headwater_lon")],
        "ext": {"lon_w": min(p[0] for p in result["divide"]),
                "lon_e": max(p[0] for p in result["divide"]),
                "lat_s": min(p[1] for p in result["divide"]),
                "lat_n": max(p[1] for p in result["divide"])},
        "ramp": RAMP,
        "vmax": m.get("elev_max", 0),
        "conf": result.get("conf_notes", []),
        "method": result.get("method", []),
        "files": result.get("files", []),
    }

    # The honesty section. If robustness was not run, say so loudly rather
    # than leaving the reader to assume it was.
    conf_notes = []
    if "iou_vs_streamburn" in m:
        conf_notes.append([
            "Stream burning",
            f"Re-running the whole pipeline with the OpenStreetMap waterway "
            f"network burned into the elevation model gives an "
            f"intersection-over-union of {m['iou_vs_streamburn']:.4f}. The "
            f"delineation is therefore "
            f"{'not' if m['iou_vs_streamburn'] > 0.99 else 'partly'} an artefact "
            f"of how flow is routed across flat ground."])
    if "iou_vs_srtm" in m:
        conf_notes.append([
            "A second elevation model",
            f"SRTM, an independent 30 m dataset, gives an IoU of "
            f"{m['iou_vs_srtm']:.3f} against Copernicus. The gap between the two "
            f"is the honest measure of uncertainty on area."])
    if "iou_vs_ana" in m:
        conf_notes.append([
            "Official ANA delineation",
            f"IoU of {m['iou_vs_ana']:.3f} against the best-matching ANA/SNIRH "
            f"ottobacia. ANA's product is itself DEM-derived, so this is "
            f"corroboration rather than ground truth."])
    if not conf_notes:
        conf_notes.append([
            "No robustness tests",
            "This run was made without --robustness, so there is no measured "
            "uncertainty attached to any number on this page. Do not quote the "
            "area as if it were known to the precision printed."])
    for w in result.get("warnings", []):
        conf_notes.append(["Caveat", w])
    D["conf"] = conf_notes
    D["method"] = result.get("method", [])
    D["files"] = [
        ["XLSX", f"{_slug(name)}.xlsx", "Summary, divide, profile, summits, "
         "hypsometry and method as separate sheets."],
        ["GEOJSON", f"{_slug(name)}.geojson", "Basin polygon, outlet and summits "
         "for QGIS / Google Earth."],
        ["JSON", f"{_slug(name)}.json", "Everything this page draws from."],
        ["PNG", f"{_slug(name)}_cut.png", "The cut rendering, transparent outside "
         "the divide."],
    ]

    js = (JS_CORE
          .replace("__DATA__", json.dumps(D, ensure_ascii=False))
          .replace("__IMG_CUT__", _b64(cut_png))
          .replace("__IMG_CTX__", _b64(ctx_png)))

    # the prose blocks, rebuilt from the data
    js += """
$('#confnotes').innerHTML = D.conf.map(([k,v])=>
  `<div class="note"><dt>${k}</dt><dd>${v}</dd></div>`).join('');
$('#methodnotes').innerHTML = D.method.map(([k,v])=>
  `<div class="note"><dt>${k}</dt><dd>${v}</dd></div>`).join('');
$('#files').innerHTML = D.files.map(([e,n,d])=>
  `<div class="file"><span class="ext">${e}</span><div><b>${n}</b><span>${d}</span></div></div>`).join('');
"""

    verified = any(k in m for k in ("iou_vs_srtm", "iou_vs_streamburn", "iou_vs_ana"))
    status_tag = ("Candidate &mdash; not independently verified" if not verified
                  else "Candidate &mdash; robustness tested, not ground surveyed")
    if m.get("basin_touches_bbox_edge"):
        status_tag = "TRUNCATED &mdash; basin extends beyond the downloaded area"

    status_text = (
        "Everything here is derived from public 30&nbsp;m elevation data by the "
        "pipeline described at the foot of this page. It has not been checked "
        "against a ground survey or an official Brazilian basin delineation. "
        "Read the divide-confidence section before using the boundary for "
        "anything that matters.")

    html = HTML_SHELL.format(
        name=name,
        css=CSS,
        js=js,
        lede=lede or (f"The catchment of {name}, cut along its drainage divide "
                      "&mdash; the line of highest ground separating water flowing "
                      "to this river from water flowing anywhere else."),
        location=location or "&mdash;",
        crosscheck=("NASA SRTM 1&nbsp;arc-second" if "iou_vs_srtm" in m
                    else "none run"),
        utmzone=_utm_label(epsg),
        epsg=epsg,
        conf_low=conf_low, conf_high=conf_high, prominence=prominence,
        statustag=status_tag, statustext=status_text,
        date=datetime.date.today().isoformat(),
    )

    path = os.path.join(outdir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path


def _slug(name):
    return name.lower().replace(" ", "_").replace("/", "_")


if __name__ == "__main__":
    src = sys.argv[1]
    outdir = os.path.dirname(os.path.abspath(src))
    res = json.load(open(src, encoding="utf-8"))
    slug = _slug(res["name"])
    p = build(res, outdir,
              cut_png=os.path.join(outdir, f"{slug}_cut.png"),
              ctx_png=os.path.join(outdir, f"{slug}_context.png"))
    print("wrote", p)
