"""Generate a self-contained offline graph explorer from actual graph records."""
import html
import json
from pathlib import Path

from .schema import DEFINITIONS, TABLE_COLUMNS
from .storage import json_lines, read_json


def dictionary(root):
    root = Path(root)
    lines = ["# ExFMD-CP v1 data dictionary", "",
             "Each CSV row and directed edge represents the same individual observation. JSON null / CSV empty means unavailable.", "",
             "| Feature | Unit | Definition | Native source |", "|---|---|---|---|"]
    for name, (unit, definition, source) in DEFINITIONS.items():
        lines.append(f"| {name} | {unit} | {definition} | `{source}` |")
    lines += ["", "Non-feature columns: " + ", ".join(f"`{k}`" for k in TABLE_COLUMNS if k not in DEFINITIONS), "",
              "`timestamp` is explicit simulator seconds, never wall time. `acquisition_monotonic_s` is recorder process time (seconds), not comparable across processes/runs.",
              "`frame_id` is the CARLA producer frame when present. Legacy frame/time remain null. `sequence_index` orders acquisition events only.",
              "`observer_id` is a recorded ROS namespace or caller-declared identity; no ITS station ID mapping is guessed.",
              "`track_key` scopes local IDs by run, observer and tracker epoch; decreasing hits starts a new inferred epoch. Unsignalled tracker ID reuse remains unresolved.",
              "`velocity_status` marks undeclared frames and initialization; raw zero velocities are retained, not validated measurements.",
              "`reference_refs` link exact run/frame only and never assert object identity. Physical measurements and source actor IDs remain in reference/raw storage.",
              "Annotations use observation_id in both representations. Unknown labels stay null; F2MD outputs are never labels.", ""]
    lines += ["## Graph-level context", "", "| Field | Definition/source | Unit | Availability |",
              "|---|---|---|---|",
              "| run_id | Caller-assigned recording scope | identifier | Required |",
              "| timestamp | Producer measurement_time_s in declared simulation time_base | s | Null for legacy |",
              "| weather | Explicit recorded run metadata; no source-code default substitution | native structured metadata | Null if not recorded |",
              "| traffic_density | Explicit recorded run metadata; preserve its declared definition/units | native metadata units | Null if not recorded |",
              "| simulation_configuration | Archived run configuration / explicitly supplied metadata | structured metadata | Null if not recorded |",
              "| sensor_configuration | Recorded sensor attributes and mount configuration | native structured metadata | Null if not recorded |", ""]
    (root / "metadata" / "data_dictionary.md").write_text("\n".join(lines), encoding="utf-8")


def visualize(root):
    root = Path(root)
    graphs = list(json_lines(root / "graphs" / "graphs.jsonl"))
    quality = read_json(root / "reports" / "quality.json")
    availability = "".join(f"<tr><td>{html.escape(k)}</td><td>{v['present']}</td><td>{v['missing']}</td></tr>"
                           for k, v in quality["feature_availability"].items())
    # Escape script terminators: identifiers and categories may be arbitrary strings.
    data = json.dumps(graphs, ensure_ascii=True).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    document = r'''<!doctype html><html lang="en"><meta charset="utf-8"><title>ExFMD-CP observation graphs</title>
<style>body{font:16px system-ui;margin:30px;background:#f4f7fc;color:#172844}svg{background:white;border:1px solid #aab9d0;border-radius:10px}input{width:70%}table{border-collapse:collapse}td,th{padding:7px;border:1px solid #aab9d0}p{max-width:1100px}pre{white-space:pre-wrap}button{padding:7px 14px}</style>
<h1>ExFMD-CP observation graphs</h1><p>Directed station → observer-scoped track relationships. Layout is topological; positions below are native measurements, and no global coordinate alignment is implied. All individual edges are retained. Use the slider to inspect successive recorded frames.</p>
<p id="summary"></p><button id="prev">Previous</button> <input id="frame" type="range" min="0" value="0" step="1"> <button id="next">Next</button><p id="label"></p>
<svg id="graph" viewBox="0 0 1000 520" width="100%" style="max-width:1100px" aria-label="Directed observation graph"></svg>
<h2>Nodes and edges by recorded graph</h2><svg id="timeline" viewBox="0 0 1000 180" width="100%" style="max-width:1100px"></svg><p>Blue: nodes. Orange: edges. Horizontal axis: graph order, not inferred simulation time.</p>
<h2>Observation details</h2><pre id="detail"></pre><h2>Feature availability</h2><table><tr><th>Feature</th><th>Present</th><th>Missing</th></tr>__AVAILABILITY__</table>
<script>const graphs=__DATA__;const slider=document.querySelector('#frame');slider.max=Math.max(0,graphs.length-1);
const ns='http://www.w3.org/2000/svg';function el(name,attrs,text){const e=document.createElementNS(ns,name);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);if(text!==undefined)e.textContent=text;return e}
function draw(){const i=Number(slider.value),g=graphs[i],svg=document.querySelector('#graph');svg.replaceChildren();if(!g){document.querySelector('#label').textContent='No recorded graphs available';return}
document.querySelector('#label').textContent=`${i+1}/${graphs.length} · ${g.graph_id} · ${g.timestamp===null?'simulation timestamp unavailable':g.timestamp+' s ('+g.time_base+')'} · ${g.node_ids.length} nodes · ${g.observation_ids.length} edges`;
const defs=el('defs',{}),marker=el('marker',{id:'arrow',viewBox:'0 0 10 10',refX:18,refY:5,markerWidth:7,markerHeight:7,orient:'auto-start-reverse'});marker.append(el('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'#dc7a28'}));defs.append(marker);svg.append(defs);
const stations=g.node_types.map((v,j)=>v==='station'?j:-1).filter(j=>j>=0),objects=g.node_types.map((v,j)=>v==='observed_track'?j:-1).filter(j=>j>=0);const pos={};stations.forEach((j,k)=>pos[j]=[170,70+(k+1)*360/(stations.length+1)]);objects.forEach((j,k)=>pos[j]=[700,30+(k+1)*450/(objects.length+1)]);
g.observation_ids.forEach((oid,j)=>{const a=pos[g.edge_index[0][j]],b=pos[g.edge_index[1][j]],line=el('line',{x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke:'#dc7a28','stroke-width':2,'marker-end':'url(#arrow)'});line.append(el('title',{},oid));svg.append(line)});
g.node_ids.forEach((id,j)=>{const p=pos[j];svg.append(el('circle',{cx:p[0],cy:p[1],r:19,fill:g.node_types[j]==='station'?'#145bb5':'#179879'}));svg.append(el('text',{x:p[0]+26,y:p[1]+5,'font-size':13},g.node_types[j]==='station'?'station '+(stations.indexOf(j)+1):'track '+(g.track_keys[j]||'unresolved').split('/').at(-1)));svg.lastChild.append(el('title',{},id))});
document.querySelector('#detail').textContent=JSON.stringify({observation_ids:g.observation_ids,edge_attr_columns:g.edge_attr_columns,edge_attr:g.edge_attr,edge_categorical:g.edge_categorical,annotation_refs:g.annotation_refs,reference_refs:g.reference_refs},null,2)}
slider.oninput=draw;document.querySelector('#prev').onclick=()=>{slider.value=Math.max(0,Number(slider.value)-1);draw()};document.querySelector('#next').onclick=()=>{slider.value=Math.min(Number(slider.max),Number(slider.value)+1);draw()};
document.querySelector('#summary').textContent=`${graphs.length} recorded graphs; ${graphs.reduce((a,g)=>a+g.observation_ids.length,0)} observations. Missing values stay null. Labels require separate independent verification.`;
const ts=document.querySelector('#timeline'),maximum=Math.max(1,...graphs.map(g=>g.node_ids.length),...graphs.map(g=>g.observation_ids.length));for(const [field,color]of [['node_ids','#145bb5'],['observation_ids','#dc7a28']]){const points=graphs.map((g,i)=>`${20+i*960/Math.max(1,graphs.length-1)},${160-g[field].length*140/maximum}`).join(' ');ts.append(el('polyline',{points,fill:'none',stroke:color,'stroke-width':3}))}draw();</script></html>'''
    path = root / "reports" / "explorer.html"
    path.write_text(document.replace("__AVAILABILITY__", availability).replace("__DATA__", data), encoding="utf-8")
    dictionary(root)
    return path
