import {$,esc} from "./forms.js";

export async function restore(file){
  if(!file || file.size>64*1024**2)throw Error("Choose a snapshot or ZIP up to 64 MiB. Larger files require SDK review.");
  const response=await fetch("/api/mission/restore",{method:"POST",body:file,
    headers:{"Content-Type":file.name.toLowerCase().endsWith(".zip")?"application/zip":"application/json","X-Theatryx":"studio"}});
  const data=await response.json();
  if(!response.ok)throw Error(data.error||"Could not restore evidence.");
  return data;
}

export function journey(request,go,resume){
  const stages=["Home","Define","Design","Analyze","Results","Compare","Verify","Report"];
  const questions=[
    ["network","Will another station reduce blackout?","Compare access, longest gap and coverage"],
    ["short","Can we detect a brief contact?","Check duration, search spacing and tolerance"],
    ["revisit","How long between visits?","Check the longest gap against a limit"],
    ["competing","Which requests can we schedule?","Trace priority and sensor conflicts"],
    ["delivery","Will the data arrive in time?","Follow acquisition through downlink"],
    ["power","Can we sustain the schedule?","Inspect battery reserve and rejected tasks"],
    ["campaign","How robust is this design?","Test assumptions across sampled inputs"],
    ["trade","Which design should we choose?","Screen a grid, compare and replay trials"]
  ];
  const report=err=>{$("work-state").textContent=err.message};
  const run=fn=>async()=>{try{await fn()}catch(err){report(err)}};
  $("stages").innerHTML=stages.map(s=>'<button id="stage-'+s.toLowerCase()+'" aria-label="'+s+' stage">'+s+'</button>').join("");
  $("questions").innerHTML=questions.map(([key,title,help])=>'<button id="ask-'+key+'"><strong>'+title+'</strong><small>'+help+'</small></button>').join("");
  const buttons=[...$("stages").querySelectorAll("button")];
  // Prevent a second navigation from overtaking the requested definition or snapshot.
  let loading=false;
  async function opening(fn){
    if(loading)throw Error("Wait for the selected work to open.");
    loading=true;
    buttons.forEach(el=>el.disabled=true);
    $("stages").setAttribute("aria-busy","true");
    try{return await fn()}
    finally{
      buttons.forEach(el=>el.disabled=false);
      $("stages").removeAttribute("aria-busy");
      loading=false;
    }
  }
  $("stages").onkeydown=ev=>{
    const i=buttons.indexOf(ev.target);
    if(i<0||ev.altKey||ev.ctrlKey||ev.metaKey)return;
    const offset={ArrowRight:1,ArrowLeft:-1}[ev.key];
    if(!offset)return;
    ev.preventDefault();
    buttons[(i+offset+buttons.length)%buttons.length].focus();
  };
  function jump(after){
    if(after.nextElementSibling?.classList.contains("workflow-jump"))return;
    const shortcut=document.createElement("button");
    shortcut.className="workflow-jump";
    shortcut.textContent="Go to workflow steps";
    shortcut.onclick=()=>buttons.find(el=>el.hasAttribute("aria-current"))?.focus();
    after.after(shortcut);
  }
  jump($("m-title"));
  for(const [key] of questions)$("ask-"+key).onclick=run(()=>opening(()=>go("Question",key)));
  for(const s of stages)$("stage-"+s.toLowerCase()).onclick=run(async()=>{
    if($("mission").querySelector("progress"))throw Error("Finish or cancel the calculation first.");
    await go(s);
  });
  function stage(name,context=""){
    for(const s of stages){
      const el=$("stage-"+s.toLowerCase());
      if(s===name)el.setAttribute("aria-current","step");else el.removeAttribute("aria-current");
    }
    $("work-context").textContent=context;
    $("work-context").title=context;
    $("work-state").textContent="";
  }
  $("restore").onchange=async ev=>{
    const file=ev.target.files[0];ev.target.value="";
    if(!file)return;
    const msg=$("restore-message");msg.textContent="Checking evidence…";
    try{await opening(async()=>{const data=await restore(file);msg.textContent="";await resume(data.kind,data)})}
    catch(err){msg.textContent=err.message}
  };
  let refresh=0;
  async function home(){
    stage("Home","Local library");
    const ticket=++refresh;
    const [drafts,studies,trades]=await Promise.all(["draft/list","list","trade/list"].map(k=>request(k)));
    if(ticket!==refresh)return;
    const items=[...drafts.items.map(x=>({...x,draft:true})),
      ...studies.items.map(x=>({...x,kind:"study"})),...trades.items.map(x=>({...x,kind:"trade"}))];
    const holder=$("resume-work");
    holder.innerHTML=items.map((item,i)=>'<div><button data-kind="'+esc(item.kind)+'" id="resume-'+i+'"><small>'+esc((item.draft?"Draft":"Snapshot")+" · "+item.kind)+'</small><strong>'+esc(item.name)+'</strong><small>'+esc(item.summary||item.updated||item.created)+'</small></button>'+
      (item.draft?'<button id="discard-'+i+'">Discard draft</button>':"")+'</div>').join("")||'<p>Study drafts and completed snapshots will appear here.</p>';
    items.forEach((item,i)=>{
      $("resume-"+i).title=[item.updated||item.created,item.fingerprint,item.parent&&"Parent "+item.parent].filter(Boolean).join(" · ");
      $("resume-"+i).onclick=run(()=>opening(async()=>resume(item.kind,await request(item.draft?"draft/open":item.kind==="trade"?"trade/open":"open",{id:item.id}),item.draft)));
      if(item.draft)$("discard-"+i).onclick=run(async()=>{
        if(!confirm("Discard the draft of "+item.name+"? Saved snapshots are preserved."))return;
        const response=await request("draft/save",{...item,seq:item.seq+1,data:null});
        await home();
        if(!response.saved)throw Error("Draft changed in another window. Review it before discarding.");
      });
    });
  }
  return {stage,home:run(home),opening,jump};
}

// Drafts contain partial form values separately from validated, immutable snapshots.
export function drafts(request){
  let active=null;
  const pending=new Set();
  const keys=new WeakMap();
  const inputs=()=>Array.from($("m-body").querySelectorAll("input[id]:not([type=file]),select[id],textarea[id]")).filter(el=>!el.closest(".architecture"));
  function track(kind,definition,restored){
    const state=restored||keys.get(definition)||{id:crypto.randomUUID(),seq:0,kind};
    keys.set(definition,state);active={state,definition};
    if(restored){
      if(restored.data.fields["tr-kind"]&&$("tr-kind")){
        $("tr-kind").value=restored.data.fields["tr-kind"];$("tr-kind").onchange?.();
      }
      for(const el of inputs()){
        const value=restored.data.fields[el.id];
        if(value===undefined)continue;
        if(el.type==="checkbox")el.checked=value;
        else if(el.multiple)Array.from(el.options).forEach(o=>o.selected=value.includes(o.value));
        else el.value=value;

      }
      $("work-state").textContent="Recovered draft";
    }
  }
  function save(){
    if(!active)return;
    const {state,definition}=active;
    const fields=Object.fromEntries(inputs().map(el=>[el.id,el.type==="checkbox"?el.checked:
      el.multiple?Array.from(el.selectedOptions,opt=>opt.value):el.value]));
    const seq=++state.seq;
    const name=(fields["m-name"]||fields["tr-name"]||"Untitled").slice(0,160);
    $("work-state").textContent="Saving draft…";
    const view=$("m-body").querySelector(".architecture")?.architectureView?.();
    const job=request("draft/save",{id:state.id,seq,kind:state.kind,name,data:{definition,fields,view}})
      .then(d=>{
        if(seq!==state.seq||active?.state!==state)return false;
        $("work-state").textContent=d.saved?"Draft saved":"Draft conflict · save definition";
        return d.saved;
      })
      .catch(()=>{
        if(seq===state.seq&&active?.state===state)$("work-state").textContent="Draft save failed · save definition";
        return false;
      })
      .finally(()=>pending.delete(job));
    pending.add(job);
    return job;
  }
  $("m-body").addEventListener("input",ev=>{if(!ev.target.closest(".architecture"))save()});
  window.addEventListener("beforeunload",ev=>{if(pending.size){ev.preventDefault();ev.returnValue=true}});
  return {track,save,leave:()=>{active=null},flush:()=>Promise.all(pending)};
}

export function eventInput(value){
  return '<label>Shortest relevant event (seconds, optional) <input id="event-min" value="'+esc(value??"")+'" type="number" min="0" step="any"></label><small>Use a search step at most half this duration. Stable grids can miss short events. Cancelling preserves the original snapshot.</small>';
}
export function eventSettings(){
  const input=$("event-min");
  if(input.validity.badInput||input.value!==""&&!(input.valueAsNumber>0))throw Error("Enter a positive event duration or leave it blank.");
  return {minimum_event_s:input.value===""?null:input.valueAsNumber};
}
export const signed=x=>Number.isFinite(x)?(x>0?"+":"")+String(Number(x.toPrecision(8))):"—";
