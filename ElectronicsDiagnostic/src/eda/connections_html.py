"""Extracted-connections HTML view — an interactive board map for a case.

v1.1.4, from the auditor's suggestion. `case html [path]` writes a
self-contained HTML file: the attached boardview / netlist rendered as
an SVG board with clickable parts, pads colored by net, a part table and
a net list. Clicking a part shows WHERE it connects (which net, who else
is on that net) — the terminal `where`/`net` commands, visually.

Honest naming (the auditor's exact point): this is titled "EXTRACTED
CONNECTIONS", never "schematic" — it is derived from the attached
boardview/netlist file, and it is NOT the device's original schematic
(no routing geometry, no part numbers, guessed values flagged).
"""
from __future__ import annotations

import html
import json
import os
from typing import Any, Dict, Optional

_KIND_COLORS = {
    "ic": "#8ab4f8", "resistor": "#f28b82", "capacitor": "#fdd663",
    "diode": "#81c995", "inductor": "#c58af9", "fuse": "#ff8b66",
    "connector": "#78d9ec", "battery": "#fcad70", "switch": "#a8dab5",
    "testpoint": "#e8eaed", "generic": "#9aa0a6",
}

_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Extracted connections — {title}</title>
<style>
:root {{ --bg:#101418; --panel:#171d24; --line:#2a3441; --tx:#dbe2ea;
  --dim:#8b98a8; --acc:#8ab4f8; }}
* {{ box-sizing:border-box; margin:0 }}
body {{ background:var(--bg); color:var(--tx);
  font:14px/1.5 "Segoe UI",system-ui,sans-serif; }}
header {{ padding:clamp(10px,2.5vw,22px); border-bottom:1px solid var(--line) }}
h1 {{ font-size:clamp(1.05rem,3.2vw,1.5rem); letter-spacing:.4px }}
h1 small {{ color:var(--acc); }}
.sub {{ color:var(--dim); font-size:clamp(.75rem,2vw,.9rem); margin-top:4px;
  max-width:70ch }}
.wrap {{ display:flex; flex-wrap:wrap; gap:clamp(8px,1.5vw,18px);
  padding:clamp(8px,1.5vw,18px); }}
.board {{ flex:2 1 420px; min-width:min(100%,340px); background:var(--panel);
  border:1px solid var(--line); border-radius:10px; padding:8px; }}
svg {{ width:100%; height:auto; display:block; }}
.side {{ flex:1 1 300px; min-width:min(100%,280px); display:flex;
  flex-direction:column; gap:8px; }}
.panel {{ background:var(--panel); border:1px solid var(--line);
  border-radius:10px; overflow:hidden }}
.tabs {{ display:flex; }}
.tabs button {{ flex:1; background:none; border:0; color:var(--dim);
  padding:8px 6px; cursor:pointer; font:inherit; border-bottom:2px solid
  transparent }}
.tabs button.on {{ color:var(--tx); border-bottom-color:var(--acc) }}
input {{ width:100%; padding:8px 10px; background:#0c1014; color:var(--tx);
  border:0; border-bottom:1px solid var(--line); font:inherit }}
.list {{ max-height:min(46vh,420px); overflow:auto }}
.tblwrap {{ overflow-x:auto; max-height:min(46vh,420px) }}
table {{ border-collapse:collapse; width:100%; font-size:.85rem }}
th,td {{ text-align:left; padding:5px 10px; white-space:nowrap }}
th {{ color:var(--dim); font-weight:500; border-bottom:1px solid var(--line);
  position:sticky; top:0; background:var(--panel) }}
tr.hl {{ background:#1d2f45 }}
td .g {{ color:var(--dim); font-size:.75rem }}
.net {{ display:inline-block; margin:2px 4px 2px 0; padding:2px 8px;
  border-radius:10px; background:#0c1014; border:1px solid var(--line);
  cursor:pointer; font-size:.78rem }}
.net:hover {{ border-color:var(--acc) }}
.foot {{ color:var(--dim); font-size:.78rem; padding:0 4px 6px }}
.pop {{ padding:10px 12px; border-bottom:1px solid var(--line);
  display:none }}
.pop.on {{ display:block }}
.pop h3 {{ font-size:.95rem; margin-bottom:4px }}
.pop .n {{ color:var(--acc) }}
svg rect.c, svg circle.p {{ cursor:pointer }}
svg .dimmed {{ opacity:.16 }}
@media (max-width:640px) {{ .list {{ max-height:34vh }} }}
</style>
</head>
<body>
<header>
  <h1>EXTRACTED CONNECTIONS <small>— {title}</small></h1>
  <p class="sub">Connections extracted from the attached
  {source_kind}: <b>{source_path}</b> · {n_parts} parts · {n_nets} nets
  · generated {stamp}.<br>
  This is a net-name connectivity view derived from that file — it is
  <b>not the device's original schematic</b>: there is no copper
  routing, and unvalued parts carry placeholder numbers (marked
  “guess” below).</p>
</header>
<div class="wrap">
  <div class="board">
    <svg viewBox="0 0 {bw} {bh}" id="board" role="img"
      aria-label="board map of {title}">
      <rect x="0" y="0" width="{bw}" height="{bh}" rx="1.5"
        fill="#0a2b1e" stroke="#1d5c42" stroke-width="0.35"/>
      <g id="gVias"></g><g id="gPads"></g><g id="gParts"></g>
      <g id="gLabels"></g>
    </svg>
    <p class="foot">side: <span id="sideLbl">both</span> ·
      click a part or pad to list its connections · click a net chip to
      highlight everyone on it</p>
  </div>
  <div class="side">
    <div class="panel pop" id="pop">
      <h3 id="popT"></h3><div id="popB"></div>
    </div>
    <div class="panel">
      <div class="tabs">
        <button id="tParts" class="on">Parts</button>
        <button id="tNets">Nets</button>
        <button id="tTop">Top</button>
        <button id="tBot">Bottom</button>
      </div>
      <input id="q" placeholder="filter… (ref, kind, net)"
        aria-label="filter parts and nets">
      <div class="tblwrap" id="pParts"><table>
        <thead><tr><th>Ref</th><th>Kind</th><th>Value</th>
          <th>Side</th><th>Nets</th></tr></thead>
        <tbody id="tbParts"></tbody></table></div>
      <div class="list" id="pNets" hidden></div>
    </div>
  </div>
</div>
<script>
const DATA = {data};
const $ = (s)=>document.querySelector(s);
const esc = (s)=>String(s??"").replace(/[&<>"]/g,
  c=>({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}}[c]));
const netColor = (n)=>{{ let h=0;
  for (const ch of String(n)) h=(h*31+ch.charCodeAt(0))%360;
  return `hsl(${{h}},65%,62%)`; }};
const parts = DATA.parts, vias = DATA.vias;
const netOf = {{}};   // net -> [refs…]
for (const p of parts) for (const pd of p.pads)
  if (pd.net) (netOf[pd.net] ??= new Set()).add(p.ref);
const svgNS = "http://www.w3.org/2000/svg";
const el = (t,at)=>{{ const e=document.createElementNS(svgNS,t);
  for (const k in at) e.setAttribute(k, at[k]); return e; }};
const gV=$("#gVias"), gP=$("#gPads"), gC=$("#gParts"), gL=$("#gLabels");
const sx=(x)=>x*DATA.scale, sy=(y)=>DATA.bh-y*DATA.scale;
function draw() {{
  gV.innerHTML=gP.innerHTML=gC.innerHTML=gL.innerHTML="";
  const S = DATA.side;
  for (const v of vias) {{
    if (S!=="both" && v.side!==S) continue;
    const c=el("circle",{{cx:sx(v.x),cy:sy(v.y),r:.55,fill:netColor(v.net),
      stroke:"#0008","data-net":v.net,class:"p"}});
    c.addEventListener("click",()=>showNet(v.net)); gV.appendChild(c);
  }}
  for (const p of parts) {{
    const on = S==="both"||p.side===S||p.tht;
    const cx=sx(p.x), cy=sy(p.y), w=Math.max(p.w,.9), h=Math.max(p.h,.9);
    if (on) {{
      const r=el("rect",{{x:cx-w/2,y:cy-h/2,width:w,height:h,rx:.28,
        fill:DATA.kc[p.kind]||"#777",stroke:"#000a","data-ref":p.ref,
        class:"c"}});
      r.addEventListener("click",()=>showPart(p.ref)); gC.appendChild(r);
      const t=el("text",{{x:cx,y:cy+w/2-0.18,"text-anchor":"middle",
        "font-size":"1.1",fill:"#fff","pointer-events":"none"}});
      t.textContent=p.ref; gL.appendChild(t);
    }}
    for (const pd of p.pads) {{
      if (S!=="both" && !p.tht && p.side!==S) continue;
      const c=el("circle",{{cx:sx(p.x+pd.x),cy:sy(p.y+pd.y),r:.5,
        fill:pd.net?netColor(pd.net):"#666","data-net":pd.net||"",
        "data-ref":p.ref,class:"p"}});
      c.addEventListener("click",()=>pd.net?showNet(pd.net):showPart(p.ref));
      gP.appendChild(c);
    }}
  }}
}}
function showPart(ref) {{
  const p=parts.find(q=>q.ref===ref); if(!p) return;
  const rows=p.pads.map(pd=>`<tr><td>${{esc(pd.name)}}</td><td>${{
    pd.net?`<span class="n" style="color:${{netColor(pd.net)}}">{{
    esc(pd.net)}}</span>`:"— no net"}}</td><td>${{
    pd.net&&netOf[pd.net]?esc([...netOf[pd.net]].filter(r=>r!==ref)
    .join(", ")||"—"):"—"}}</td></tr>`).join("");
  $("#popT").innerHTML=`${{esc(ref)}} — ${{esc(p.kind)}}`+
    (p.value!=null?` · ${{esc(p.value)}}${{p.guess?" <span class='g'>(guess — no BOM)</span>":""}}`:"");
  $("#popB").innerHTML=`<table><thead><tr><th>Pin</th><th>Net</th>
    <th>Also on this net</th></tr></thead><tbody>${{rows}}</tbody></table>`;
  $("#pop").classList.add("on"); highlight({{ref}});
}}
function showNet(net) {{
  const refs=[...(netOf[net]||[])];
  $("#popT").innerHTML=`net ${{esc(net)}}`;
  $("#popB").innerHTML=`connected parts (${{refs.length}}):
    <div>${{refs.map(r=>`<span class="net" style="color:${{
    netColor(net)}}" onclick="showPart('${{esc(r)}}')">${{
    esc(r)}}</span>`).join("")}}</div>`;
  $("#pop").classList.add("on"); highlight({{net}});
}}
window.showPart=showPart; window.showNet=showNet;
function highlight(sel) {{
  for (const e of document.querySelectorAll("#board .c,#board .p")) {{
    const ok = sel.ref ? e.dataset.ref===sel.ref
      : e.dataset.net===sel.net;
    e.classList.toggle("dimmed", !ok);
  }}
}}
function clearHl() {{
  document.querySelectorAll(".dimmed").forEach(e=>
    e.classList.remove("dimmed"));
}}
function tab(t) {{
  $("#pParts").hidden=t!=="parts"; $("#pNets").hidden=t!=="nets";
  $("#tParts").classList.toggle("on",t==="parts");
  $("#tNets").classList.toggle("on",t==="nets");
}}
$("#tParts").onclick=()=>tab("parts"); $("#tNets").onclick=()=>tab("nets");
$("#tTop").onclick=()=>{{DATA.side="F";$("#sideLbl").textContent="top";draw();}};
$("#tBot").onclick=()=>{{DATA.side="B";$("#sideLbl").textContent="bottom";draw();}};
$("#tParts").ondblclick=$("#tBot").ondblclick=()=>{{
  DATA.side="both";$("#sideLbl").textContent="both";draw();}};
function fill() {{
  const q=$("#q").value.toLowerCase();
  $("#tbParts").innerHTML=parts.filter(p=>
    !q||(p.ref+" "+p.kind+" "+p.pads.map(d=>d.net).join(" "))
    .toLowerCase().includes(q)).map(p=>
    `<tr onmouseover="highlight({{ref:'${{esc(p.ref)}}'}})" onmouseout="clearHl()"
      onclick="showPart('${{esc(p.ref)}}')"><td><b>${{esc(p.ref)}}</b></td>
      <td>${{esc(p.kind)}}</td><td>${{esc(p.value??"")}}${{
      p.guess?" <span class='g'>guess</span>":""}}</td><td>${{esc(p.side)}}
      </td><td class="g">${{esc(p.pads.map(d=>d.net).filter(Boolean)
      .join(", "))}}</td></tr>`).join("");
  const nets=Object.keys(netOf).sort();
  $("#pNets").innerHTML=nets.filter(n=>!q||n.toLowerCase().includes(q))
    .map(n=>`<span class="net" style="color:${{netColor(n)}}"
      onclick="showNet('${{esc(n)}}')">${{esc(n)}}
      <span class="g">${{(netOf[n]||[]).size}}</span></span>`).join("");
}}
window.highlight=highlight; window.clearHl=clearHl;
$("#q").addEventListener("input",fill);
DATA.side="both"; draw(); fill();
</script>
</body>
</html>
"""


def render_case_html(case_id: int, out_path: Optional[str] = None) -> str:
    """Write the extracted-connections HTML for a case's attached circuit
    and return the terminal message naming the file."""
    from . import board_assist as BA
    from . import config, database

    b = BA.bundle(case_id)
    if not b:
        return ("No circuit attached. Use:  case boardview <path>\n"
                "                or:  case netlist <path.cir>")
    board = b["board"]
    comps = board.get("components", [])
    vias = board.get("vias", [])
    bw = float(board.get("w", 50) or 50)
    bh = float(board.get("h", 30) or 30)
    scale = max(bw, bh) / 120.0 if max(bw, bh) > 0 else 1.0
    net_names = set()
    parts = []
    for c in comps:
        pads = []
        for pd in c.get("pads", []):
            net = pd.get("net")
            if net:
                net_names.add(net)
            pads.append({"name": str(pd.get("name", "")),
                         "x": float(pd.get("at", (0, 0))[0]),
                         "y": float(pd.get("at", (0, 0))[1]),
                         "net": net})
        body = c.get("body", {})
        parts.append({
            "ref": str(c.get("ref", "?")), "kind": str(c.get("kind", "?")),
            "side": "F" if c.get("side") == "F" else "B",
            "tht": bool(c.get("tht", False)),
            "x": float(c.get("at", (0, 0))[0]),
            "y": float(c.get("at", (0, 0))[1]),
            "w": float(body.get("w", 2) or 2) / scale,
            "h": float(body.get("h", 2) or 2) / scale,
            "value": c.get("value") if c.get("value") is not None else None,
            "guess": bool(c.get("valueGuessed")),
            "pads": pads,
        })
    via_pts = []
    for v in vias:
        if v.get("net"):
            net_names.add(v["net"])
            via_pts.append({"x": float(v["at"][0]), "y": float(v["at"][1]),
                            "net": v["net"],
                            "side": "F" if v.get("side") == "F" else "B"})
    data = {"parts": parts, "vias": via_pts, "scale": scale,
            "kc": _KIND_COLORS, "side": "both"}
    if not out_path:
        out_path = os.path.join(str(config.app_dir("Reports")),
                                f"case{case_id}_connections.html")
    out_path = os.path.abspath(out_path)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    source = b.get("row") or {}
    src_path = str(source.get("path", "attached circuit"))
    src_kind = ("SPICE netlist" if b.get("source") == "netlist"
                else "boardview")
    html_text = _TEMPLATE.format(
        title=html.escape(str(b.get("title") or "board")),
        source_kind=src_kind, source_path=html.escape(src_path),
        n_parts=len(parts), n_nets=len(net_names),
        stamp=database.now_iso(),
        bw=round(bw, 2), bh=round(bh, 2),
        data=json.dumps(data, ensure_ascii=False),
    )
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html_text)
    return (f"EXTRACTED CONNECTIONS — written to\n  {out_path}\n"
            f"  {len(parts)} parts · {len(net_names)} nets · "
            f"source: {src_kind}\n"
            "  Open it in a browser: click parts/nets to trace "
            "connections.\n"
            "  (This is the file's extracted connectivity — NOT the "
            "device's original schematic.)")
