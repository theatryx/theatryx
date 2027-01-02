import {$,esc as e} from "./forms.js";
import {fmt,table,button as b} from "./explore.js";
import {reference} from "./findings.js";

const signed=x=>Number.isFinite(x)?(x>0?"+":"")+fmt(x):"Unavailable";
const name=r=>[r.kind,r.sensor,r.target,r.platform,r.request,r.reason].filter(Boolean).join(" · ");
const at=t=>t?e(t):"—";
const drawBar=(x,y,w,h,color)=>'<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" fill="'+color+'"/>';
function margins(checks){
  return checks.map((q,i)=>{
    const w=Number.isFinite(q.margin)?100*Math.min(1,Math.abs(q.margin)/Math.max(Math.abs(q.limit),Math.abs(q.margin),1e-12)):0;
    return '<button type="button" data-measure="'+i+'"><span>'+e(q.name)+'</span><svg aria-hidden="true" viewBox="0 0 202 14">'+
      drawBar(100,0,1,14,"#526e69")+drawBar(q.margin<0?100-w:101,3,w,8,q.margin<0?"#b24a26":"#137567")+'</svg><span>'+e(q.status+" · "+signed(q.margin)+" "+q.unit)+'</span></button>';
  }).join("");
}

export function diagnostics(host,result,c,call,prepare,map,verify,resources,report,initial){
  if(!c.checks.length){host.textContent="Add a requirement to diagnose a design.";return}
  const pin=reference(result);
  host.innerHTML='<h3>Diagnostics</h3><small>Signed margins relative to each limit · zero at center · select a row for evidence</small><div class="diag-margins">'+margins(c.checks)+'</div><div id="diag-view" aria-live="polite"></div>';
  let generation=0;
  const view=$("diag-view");
  const guard=fn=>async()=>{try{await fn()}catch(error){report(error.message)}};
  async function select(check){
    const seq=++generation;
    const m=c.checks[check];
    host.querySelectorAll("[data-measure]").forEach(btn=>btn.setAttribute("aria-pressed",String(+btn.dataset.measure===check)));
    view.textContent="Reading saved events…";
    const j=pin.checks.findIndex(x=>x.name===m.name&&x.field===m.field&&x.provider===m.provider&&x.unit===m.unit);
    const [data,base]=await Promise.all([call("diagnose",{check}),pin!==c&&j>=0?call("diagnose",{check:j,case:result.cases.indexOf(pin)}):null]);
    if(!view.isConnected||seq!==generation)return;
    const rows=[...(base?base.events.map(x=>({...x,design:pin.name})):[]),...data.events.map(x=>({...x,design:c.name}))];
    const types=[...new Set(rows.map(x=>x.kind))];
    const limit=m.op==="between"?fmt(m.limit)+" – "+fmt(m.upper):m.op+" "+fmt(m.limit);
    view.innerHTML='<h3>'+e(m.name)+'</h3><p>'+e((m.actual==null?"Missing":fmt(m.actual))+" "+m.unit+" · required "+limit+" "+m.unit+" · margin "+signed(m.margin)+" "+m.unit)+'</p>'+
      '<p>'+e(data.evidence)+'</p><p><strong>Numerical review · '+e(result.verification?.status||"Provisional")+'</strong></p>'+
      '<h4>Explore solutions</h4><small>Hypotheses only. Review inputs and workload before running. Existing results remain unchanged.</small><div class="diag-options">'+
      data.solutions.map((s,i)=>'<button type="button" data-option="'+i+'"><b>'+e(s.label)+'</b><small>'+e(s.reason)+'</small></button>').join("")+'</div>'+
      '<h4>Event timeline · UTC</h4><small>Recorded design context. Select a row to inspect the map. Gap bands mark outages, green bands show activity.</small>'+
      '<div class="m-row"><label>Event type <select id="diag-type"><option value="">All</option>'+types.map(t=>'<option>'+e(t)+'</option>').join("")+'</select></label><label>Find object or request <input id="diag-query"></label>'+
      '<label>Zoom <select id="diag-zoom"><option>1</option><option>2</option><option>4</option><option>8</option></select></label></div>'+
      (data.total>data.events.length||base?.total>base?.events.length?"<p>Partial list. Open Data Explorer for all records.</p>":"")+
      '<div id="diag-events"></div><div class="m-row">'+b("diag-prev","Previous")+b("diag-next","Next")+b("diag-resources","Resource charts and thresholds")+'</div>';
    const traces=new Map();
    for(const row of data.resources){
      if(!traces.has(row.platform))traces.set(row.platform,[]);
      traces.get(row.platform).push(row);
    }
    const extrema=[];
    for(const [platform,rows] of traces){
      for(const [key,unit,label,direction] of [["battery_wh","Wh","Lowest battery",1],["storage_mb","MB","Peak storage",-1]]){
        const peak=rows.filter(r=>Number.isFinite(r[key])).reduce((a,r)=>!a||direction*r[key]<direction*a[key]?r:a,null);
        if(peak)extrema.push([e(platform),label,fmt(peak[key])+" "+unit,e(peak.time)]);
      }
    }
    if(extrema.length)$("diag-events").insertAdjacentHTML("beforebegin",'<h4>Resource extremes'+(data.resource_total>data.resources.length?" · first 2,000 rows only":"")+'</h4>'+table(["Platform","Measure","Value","UTC"],extrema));
    const buttons=view.querySelectorAll("[data-option]");
    buttons.forEach(btn=>btn.onclick=guard(async()=>{
      const option=+btn.dataset.option;
      if(data.solutions[option].editor==="verify")return verify();
      buttons.forEach(el=>el.disabled=true);
      try{
        const proposal=await call("experiment",{check,option});
        if(btn.isConnected)await prepare(proposal);
      }finally{buttons.forEach(el=>el.disabled=false)}
    }));
    let offset=0;
    function draw(){
      const q=$("diag-query").value.trim().toLowerCase(),kind=$("diag-type").value;
      const filtered=rows.filter(r=>(!kind||r.kind===kind)&&name(r).toLowerCase().includes(q));
      const slice=filtered.slice(offset,offset+15);
      const t0=Date.parse(data.span.start),duration=Date.parse(data.span.end)-t0;
      const width=500*Number($("diag-zoom").value);
      const body=slice.map((r,i)=>{
        const x=(Date.parse(r.start)-t0)*width/duration,len=(Date.parse(r.end)-Date.parse(r.start))*width/duration;
        const bar=Number.isFinite(x+len)?'<svg width="'+width+'" height="14" aria-hidden="true">'+drawBar(0,0,width,14,"#edf3f2")+drawBar(x,1,Math.max(len,3),12,r.kind==="gaps"?"#b24a26":"#137567")+'</svg>':"No recorded time";
        return [e(r.design),e(name(r)),bar,at(r.start),at(r.end),r.start?b("event-"+i,"Map"):"—"];
      });
      $("diag-events").innerHTML=body.length?'<p>'+ (offset+1)+"–"+(offset+body.length)+" of "+filtered.length+'</p>'+table(["Design","Event","Relative time","Start UTC","End UTC","Inspect"],body):"<p>No recorded events match. Check the scope or rerun in Full for additional samples.</p>";
      slice.forEach((r,i)=>{if(r.start)$("event-"+i).onclick=guard(()=>map(result.cases.findIndex(x=>x.name===r.design),r))});
      $("diag-prev").disabled=!offset;$("diag-next").disabled=offset+15>=filtered.length;
    }
    $("diag-prev").onclick=()=>{offset-=15;draw()};
    $("diag-next").onclick=()=>{offset+=15;draw()};
    $("diag-resources").onclick=guard(resources);
    for(const key of ["type","query","zoom"])$("diag-"+key).oninput=()=>{offset=0;draw()};
    draw();
  }
  host.querySelectorAll("[data-measure]").forEach(btn=>btn.onclick=guard(()=>select(+btn.dataset.measure)));
  guard(()=>select(initial))();
}