import {$,esc as e} from "./forms.js";
import {differences} from "./explorer.js";
import {button as b,table,fmt} from "./explore.js";

const signed=v=>Number.isFinite(v)?(v>0?"+":"")+fmt(v):"—";
const show=v=>v===undefined?"Absent":typeof v==="object"?JSON.stringify(v):String(v);
export function changedInputs(left,right){
  const rows=differences(left,right);
  if(!rows.length)return '<p>Same scenario inputs.</p>';
  const cells=rows.slice(0,100).map(r=>[e(r.path.join(" / ")),e(show(r.before).slice(0,220)),e(show(r.after).slice(0,220))]);
  return '<details class="input-diff"><summary>'+rows.length+' changed inputs · '+(rows.length>1?"Combined effect. Test one setting at a time.":"Inspect the edit")+'</summary>'+
    table(["Input","Baseline","Candidate"],cells)+(rows.length>100?"First 100 shown. Inspect architecture for all inputs.":"")+'</details>';
}

export function reference(result){
  return result.cases.find(c=>c.name===result.review?.baseline)||result.cases[0];
}
export function impactView(result,c){
  const base=reference(result);
  if(base===c)return '<p>Viewing the baseline. Choose another design to compare.</p>';
  const a=result.study.designs[base.name],d=result.study.designs[c.name];
  return '<h3>Compare impact · '+e(base.name)+' → '+e(c.name)+'</h3>'+changedInputs(a,d)+
    '<div id="m-impact" role="status">Checking measurement compatibility…</div>';
}
export async function loadImpact(result,c,call){
  const host=$("m-impact");
  if(!host)return;
  const base=reference(result);
  const rows=(await call("impact",{baseline:base.name,candidate:c.name})).rows;
  if(!host.isConnected)return;
  const primary=rows.find(x=>x.status!=="—"&&Number.isFinite(x.change));
  if(primary&&$("impact-highlight")){
    const x=primary;
    $("impact-highlight").innerHTML='<b>'+e(x.name)+'</b> · '+fmt(x.before)+' → '+fmt(x.after)+' '+e(x.unit)+' · '+signed(x.change)+' '+e(x.unit)+' · margin '+signed(x.margin)+' '+e(x.unit)+' · '+e(x.status);
  }
  host.innerHTML=table(["Measure",base.name,c.name,"Change","Impact","Margin","Verdict"],
    rows.map(x=>[e(x.name+" ("+x.unit+")"),fmt(x.before),fmt(x.after),signed(x.change),e(x.effect),signed(x.margin),e(x.status)]))+
     '<small>Requirement impact follows the signed margin. Objectives follow their chosen direction. Review the input differences and the same evaluated scope before attributing a change.</small>';
}
export function overview(result,c){
  const feasible=result.cases.filter(x=>x.status==="PASS").map(x=>x.name);
  const v=result.verification,baseline=reference(result),note=result.review;
  const limited=c.checks.filter(m=>m.mandatory&&m.status!=="PASS");
  const trials=c.trials||[];
  return '<section class="decision"><h3>Decision summary</h3>'+
    (baseline===c?"":'<div id="impact-highlight"></div>')+
    '<p><b>Nominally feasible</b> · '+e(feasible.join(", ")||"No confirmed design")+'</p>'+
    (limited.length?'<p><b>Investigate</b> · '+limited.map(m=>e(m.name)+" ("+signed(m.margin)+" "+e(m.unit)+")").join(" · ")+' '+b("m-why","Why did this fail?")+'</p>':"")+
    '<small><b>Numerical check</b> · '+e(v?.status||"Provisional")+' · '+(v?.status==="verified"&&!result.warnings?.length?"Stable on tested grids":"Recommendation withheld until unresolved checks are addressed")+
    '<br><b>Uncertainty</b> · '+(trials.length?trials.length+" variants · "+c.failures+" calculation failures":"No sampled campaign for this design")+
    '<br><b>Independent evidence</b> · '+(v?.references?.length?"Reference comparisons available in Verify. Review their scope.":"No independent validation attached")+'</small>'+
    (v?.issues?.length?'<p class="m-alert">'+e(v.issues[0])+'</p>':"")+
    '<div class="m-row"><b>'+e((note?.baseline?"Pinned baseline · ":"Baseline · ")+baseline.name)+'</b>'+b("m-pin","Pin baseline")+b("m-try","Try a change",true)+'</div>'+
    (note?.candidate?'<p>Engineer selection · '+e(note.candidate)+" · "+e(note.reason)+'</p>':"")+
    '<details><summary>Record this design and rationale</summary><div class="m-row"><label>Why retain '+e(c.name)+'?<input maxlength="2000" id="m-rationale" value="'+e(note?.candidate===c.name?note.reason:"")+'"></label>'+b("m-record","Save selection")+'</div><small>This annotation leaves the computed verdict unchanged.</small></details></section>';
}

export function investigations(result,c){
  const convergence=(result.verification?.convergence||[]).filter(x=>x.design===c.name);
  return c.checks.map((m,i)=>{
    if(m.status==="PASS"&&!convergence.some(r=>r.checks?.some(q=>q.name===m.name&&q.status!=="PASS")))return "";
    const f=c.diagnostics?.[i];
    const grids=convergence.map(r=>r.checks?.find(q=>q.name===m.name)).filter(Boolean);
    const values=m.actual==null?"Missing evidence":fmt(m.actual)+" "+e(m.unit);
    const relation=m.op==="between"?fmt(m.limit)+" – "+fmt(m.upper):e(m.op)+" "+fmt(m.limit);
    return '<details class="diagnostic"><summary>Why? · '+e(m.name)+" · "+e(m.status)+'</summary><div class="finding"><b>'+(m.mandatory?"Mandatory":"Advisory")+" · "+values+' · required '+relation+" "+e(m.unit)+" · margin "+signed(m.margin)+" "+e(m.unit)+'</b>'+
      '<p>'+e(f?.evidence||m.reason||"Run this preview to retain the supporting events.")+'</p>'+
      (grids.length?'<p>Nominal → finer grids · '+grids.map(q=>signed(q.margin)+" "+e(q.unit)+" "+e(q.status)).join(" → ")+'</p>':"")+
      (f?'<p><b>Experiment to try</b> · '+e(f.experiment)+'</p>':"")+
      '<div class="m-row">'+b("m-focus"+i,"Inspect "+(f?.focus||result.study.analysis))+b("m-change"+i,"Try a change")+'</div></div></details>';
  }).join("");
}
