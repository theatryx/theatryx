import {architecture} from "./architecture.js";
import {restore,eventInput,eventSettings,signed} from "./journey.js";
import {$,esc as e} from "./forms.js";
import {button as b,options,table,fmt,formats} from "./explore.js";
import {tracked} from "./progress.js";

const field=(id,name,v,type="number")=>'<label>'+e(name)+'<input id="'+id+'" type="'+type+'" step="any" value="'+e(v??"")+'"></label>';
const pick=(id,name,vs,v)=>'<label>'+e(name)+'<select id="'+id+'">'+options(vs,v)+'</select></label>';
const numeric=s=>{if(!String(s).trim()||!Number.isFinite(+s))throw Error("Enter a finite number.");return +s;};
const numbers=s=>s.split(",").map(numeric);
const colors={"Pareto optimal":"#007264","Dominated":"#536d92","Infeasible":"#b74023","Undetermined":"#896511"};
const status=d=>'<strong style="color:'+colors[d.classification]+'">'+e(d.classification)+'</strong>';
const cell=v=>typeof v==="object" && v!==null?e(JSON.stringify(v)):fmt(v);
const view=(rows,keys)=>table(keys,rows.map(r=>keys.map(k=>cell(r[k]))));
const keys=rows=>[...new Set(rows.flatMap(r=>Object.keys(r)))];
const exampleNames={network:"Ground network sizing",delivery:"Camera and downlink",image:"Image to analyst deadline",robustness:"Processing uncertainty",regional:"Regional mission sizing"};
const descriptions={network:"Start here · Compare stations, elevation masks and blackouts.",delivery:"16 configurations · Inspect delivery without a processing model.",image:"Trade radio power against deadline margin. Requires Ground processing.",robustness:"Replay 25 shared delay samples across three designs. Requires Ground processing.",regional:"Compare four 480-pair days sequentially. Allow several minutes."};

export function tradeWorkspace({api,fullEditor,fork,show,bind,body,download,replay,message,work,stage,opening}){
 let st,r,selected=0,other=0,filter="All",sort="",descending=false,provider="designs",axisX,axisY,mode="pareto",busy=false;
 let trial=null, refreshMatrix=null, chartRevision=0;
 const reasons=new Map();
 const call=(op,data={})=>api("mission/trade/"+op,{id:r?.id,...data});
 // A snapshot is immutable. Share in-flight reads and reserve the other job slot
 // for an immediate replay, export or reassessment, even on a large comparison.
 const reads=new Map();
 let readTail=Promise.resolve();
 function data(provider){
    const id=r.id,key=id+":"+provider;
    if(!reads.has(key)){
       const request=readTail.then(()=>api("mission/trade/data",{id,provider}))
         .then(x=>x.rows).finally(()=>reads.delete(key));
       reads.set(key,request);
       readTail=request.then(()=>{},()=>{});
    }
    return reads.get(key);
 }
 function top(title,step=""){
   show(title,b("tr-library","Trade library")+(st?b("tr-edit","Edit trade")+b("tr-definition","Save definition"):"")+(r?b("tr-zip","Evidence ZIP"):""));
   stage(({define:"Define",variables:"Design",preview:"Analyze",compare:"Compare",verify:"Verify",data:"Report"})[step]||"Define",st?st.base.name+(r?" · "+r.verification.status:""):title);
   bind("tr-library",library);bind("tr-edit",()=>edit(structuredClone(st)));
   bind("tr-definition",()=>download("trade-definition.json",JSON.stringify(st,null,2),"application/json"));
   bind("tr-zip",()=>send("zip","designs"));
   const tabs=[["define","Define",library],["variables","Variables",()=>edit(st)],["requirements","Requirements",()=>document.getElementById("tr-rules")?.scrollIntoView()],["preview","Run",preview],["compare","Compare",compare],["verify","Verify",verify],["data","Data Explorer",explore]];
   $("m-tabs").innerHTML=tabs.map(([id,label],i)=>b("tr-"+id,(i<6?(i+1)+" · ":"")+label,id===step)).join("");
   tabs.forEach(([id,,fn],i)=>{
      const el=$("tr-"+id);
      el.disabled=!!(i&&!st||i>3&&!r);
      bind(el.id,async()=>{
         if(id==="variables")sync();
         if(id==="requirements"&&!$("tr-rules"))await edit(st);
         await fn();
      });
   });
 }
 async function job(op,args,after){
   if(busy)return;
   busy=true;
   const controls=[...$("mission").querySelectorAll("button,input,select")].filter(el=>!el.disabled);
   controls.forEach(el=>el.disabled=true);
   const stop=event=>event.preventDefault();
   $("mission").addEventListener("cancel",stop);
   let value;
   try{
     value=await tracked(api,"mission/trade/"+op,{id:r?.id,...args},$("m-actions"));
   }finally{busy=false;controls.forEach(el=>el.disabled=false);$("mission").removeEventListener("cancel",stop)}
   return after(value);
 }
 async function library(){
    st=null;r=null;top("Advanced trade studies","define");
    body.innerHTML='<h2>Choose an engineering question</h2><p>Explore feasible alternatives. You decide which configuration to retain. The examples use synthetic assumptions.</p><div class="m-grid">'+Object.entries(exampleNames).map(([id,name])=>'<button class="chooser" id="tr-'+id+'">'+e(name)+'<small>'+e(descriptions[id])+'</small></button>').join("")+'</div><p>To use your own designs, open Study setup and select <strong>Explore trade</strong>. To enable the installed processing example, launch <code>theatryx studio --enable-model theatryx-example-processing</code>.</p><label>Open definition or snapshot <input id="tr-load" type="file" accept=".json,.zip"></label><h3>Saved trade snapshots</h3><div id="tr-saved"></div>';
    for(const id of Object.keys(exampleNames))bind("tr-"+id,()=>opening(async()=>edit(await call("example",{example:id}))));
    $("tr-load").onchange=async ev=>{
      try{
        const file=ev.target.files[0];
        if(file.size>64*1024**2)throw Error("Choose evidence up to 64 MiB.");
        if(!file.name.toLowerCase().endsWith(".zip")){
          const input=JSON.parse(await file.text());
          if(input.base&&!input.trials)return await edit(input);
        }
        const snapshot=await restore(file);
        if(snapshot.kind!=="trade")throw Error("Study restored. Open Saved studies.");
        await accept(snapshot);
      }catch(err){message(err.message)}
    };
    const saved=(await call("list")).items;
    if(!$("tr-saved"))return;
    $("tr-saved").innerHTML=saved.map((s,i)=>b("tr-saved-"+i,s.name+" · "+(s.summary?s.summary+" · ":"")+s.created)).join(" ")||"Completed trades appear here.";
    saved.forEach((s,i)=>bind("tr-saved-"+i,()=>opening(async()=>accept(await call("open",{id:s.id})))));
 }
 async function fromStudy(base,detail){
    if(!base.requirements.some(m=>m.mandatory)||base.sweep)throw Error("Add a mandatory requirement and start from a study without a campaign.");
    await edit({version:"3",base:structuredClone(base),axes:[],uncertainty:[],seed:42,count:1,compliance_pct:100,detail,goals:Object.fromEntries(base.objectives.map(x=>[x.name,x.direction]))});
 }
 const directions=()=>[...new Set([...st.axes,...st.base.requirements,...st.base.objectives].map(m=>m.name).concat("compliance_pct"))];
 function rules(prefix){
    return '<div class="m-row">'+st.base.requirements.map((m,i)=>field(prefix+i,m.name+" "+m.op+" "+(m.query.units?.[m.field]||m.field),m.limit)).join("")+field(prefix+"pct","Required joint compliance (%)",st.compliance_pct)+'</div><h3>Pareto objectives</h3><div class="m-row">'+directions().map((k,i)=>pick(prefix+"g"+i,k,["off","min","max"],st.goals[k]||"off")).join("")+'</div><p>All objectives count. Each measured objective uses its median across draws. Joint compliance includes all planned trials.</p>';
 }
 function readRules(prefix){
    return {limits:Object.fromEntries(st.base.requirements.map((m,i)=>[m.name,numeric($(prefix+i).value)])),compliance_pct:numeric($(prefix+"pct").value),goals:Object.fromEntries(directions().map((k,i)=>[k,$(prefix+"g"+i).value]).filter(([,v])=>v!=="off"))};
 }
 async function edit(input,draft=null){
    const fields=await call("fields",{base:input.base});
    if(!input.version||input.version!=="3")throw Error("Choose a version 3 trade definition.");
    st=input;r=null;
    top("Trade study · "+st.base.name,"variables");
    bind("tr-edit",()=>{sync();return edit(structuredClone(st))});
    body.innerHTML='<h2>'+e(st.base.objective||st.base.name)+'</h2><p>'+Object.keys(st.base.designs).map(e).join(" · ")+'</p><div class="m-row">'+field("tr-name","Study name",st.base.name,"text")+pick("tr-detail","Detail",["summary","full"],st.detail)+'</div><div id="trade-architecture"></div><h3>Controlled variables</h3><p>Each row adds a grid dimension. Linked fields receive the same value. UTC fields use offsets in seconds.</p>'+
      st.axes.map((a,i)=>'<div class="m-row">'+field("tr-values-"+i,a.name+" ("+a.unit+")",a.values.join(", "),"text")+'<details><summary>'+a.paths.length+' linked field(s)</summary>'+a.paths.map(e).join("<br>")+'</details>'+b("tr-delete-"+i,"Remove")+'</div>').join("")+
      '<h3>Operating uncertainty</h3>'+st.uncertainty.map((u,i)=>'<p>'+e(u.path+" ("+u.unit+") · "+(u.illustrative?"Illustrative":"Source supplied")+" · "+u.source+" · "+u.applicability+" · "+(u.choices?.join(", ")??(u.low+" to "+u.high+(u.mean!=null?" / mean "+u.mean+", σ "+u.sigma:""))))+" "+b("tr-drop-"+i,"Remove")+'</p>').join("")+
      (st.uncertainty.length?'<div class="m-row">'+field("tr-n","Shared trials",st.count)+field("tr-seed","Seed",st.seed)+'</div>':'<p>No sampling. One run per design.</p>')+
      '<details id="tr-new"><summary>Add a design variable or uncertain input</summary><div class="m-row">'+field("tr-find","Filter available fields","","search")+pick("tr-kind","Type",["Grid","Even spacing","Uniform","Bounded normal","Discrete"],"Grid")+'</div><label>Choose fields · Ctrl or Shift for linked values<select multiple size="5" id="tr-paths" style="width:100%"></select></label><div id="tr-values"></div>'+b("tr-add","Add variable")+'</details>'+
      (st.base.models||[]).map((m,i)=>'<h3>'+e(m.identity.id)+' parameters</h3><div class="m-row">'+Object.entries(m.parameters).filter(([,v])=>typeof v==="number").map(([k,v])=>field("tr-model-"+i+"-"+k,k+(st.uncertainty.some(u=>u.path==="model."+m.identity.id+"."+k)?" (sampled)":" (nominal)"),v)).join("")+'</div>').join("")+
      '<h3 id="tr-rules">Requirements</h3>'+rules("tr-limit-")+b("tr-review","Preview workload",true);
    const refresh=()=>{
        const paths=Object.keys(fields).filter(k=>k.toLowerCase().includes($("tr-find").value.toLowerCase())).sort();
        $("tr-paths").innerHTML=paths.map(k=>'<option value="'+e(k)+'">'+e(k+" ("+fields[k]+")")+'</option>').join("");
    };
    refresh();$("tr-find").oninput=refresh;
    const variable=()=>{
      const kind=$("tr-kind").value,grid=["Grid","Even spacing"].includes(kind);
      $("tr-values").innerHTML='<div class="m-row">'+(grid?field("tr-label","Variable name","","text"):"")+
       (["Grid","Discrete"].includes(kind)?field("tr-list","Comma-separated values","","text"):field("tr-low","Low","")+field("tr-high","High",""))+
       (kind==="Even spacing"?field("tr-steps","Number of values",3):"")+
       (kind==="Bounded normal"?field("tr-mean","Mean","")+field("tr-sigma","Standard deviation",""):"")+
       (!grid?field("tr-source","Source or rationale","","text")+field("tr-use","Applicability","","text")+pick("tr-evidence","Basis",["Illustrative","Documented source"],"Illustrative"):"")+'</div>';
    };
    variable();$("tr-kind").onchange=variable;
    bind("tr-add",async()=>{
      sync();
      const paths=Array.from($("tr-paths").selectedOptions,opt=>opt.value),unit=fields[paths[0]],kind=$("tr-kind").value;
      if(!paths.length||paths.some(p=>fields[p]!==unit))throw Error("Choose compatible fields.");
      const bounds=$("tr-low")?{low:numeric($("tr-low").value),high:numeric($("tr-high").value)}:{};
      if(["Grid","Even spacing"].includes(kind)){
        let values;
        if(kind==="Grid")values=numbers($("tr-list").value);
        else{
          const n=numeric($("tr-steps").value);
          if(!Number.isInteger(n)||n<2||n>100||bounds.low>=bounds.high)throw Error("Choose increasing bounds and 2–100 values.");
          values=Array.from({length:n},(_,i)=>i===n-1?bounds.high:bounds.low+(bounds.high-bounds.low)*i/(n-1));
        }
        const name=$("tr-label").value.trim()||paths[0];
        st.axes.push({paths,name,unit,values});
      }else{
        if(paths.length!==1)throw Error("Choose one uncertain input per distribution.");
        if(!st.uncertainty.length)st.count=25;
        st.uncertainty.push({path:paths[0],unit,...bounds,...(kind==="Discrete"?{choices:numbers($("tr-list").value)}:{}),...(kind==="Bounded normal"?{mean:numeric($("tr-mean").value),sigma:numeric($("tr-sigma").value)}:{}),source:$("tr-source").value,applicability:$("tr-use").value,illustrative:$("tr-evidence").value==="Illustrative"});
      }
      await edit(st);work.save();
    });
    st.axes.forEach((a,i)=>bind("tr-delete-"+i,()=>{sync();st.axes.splice(i,1);delete st.goals[a.name];return edit(st).then(work.save)}));
    st.uncertainty.forEach((u,i)=>bind("tr-drop-"+i,()=>{sync();st.uncertainty.splice(i,1);if(!st.uncertainty.length)st.count=1;return edit(st).then(work.save)}));
    const spec=st;
    architecture($("trade-architecture"),{api,study:spec.base,trade:spec,detail:spec.detail,sync,view:draft?.data.view,
      full:fullEditor(spec.base),save:async()=>{
        await edit(spec);
        $("trade-architecture").scrollIntoView({block:"start"});
        return work.save();
      }});
    work.track("trade",st,draft);
    bind("tr-review",preview);
    bind("tr-definition",()=>{sync();download("trade-definition.json",JSON.stringify(st,null,2),"application/json")});
 }
 function sync(){
    if(!$("tr-rules"))return;
    const values=readRules("tr-limit-");
    st.base.requirements.forEach(m=>m.limit=values.limits[m.name]);
    st.compliance_pct=values.compliance_pct;st.goals=values.goals;
    st.base.name=$("tr-name").value;st.detail=$("tr-detail").value;
    st.axes.forEach((a,i)=>a.values=numbers($("tr-values-"+i).value));
    if(st.uncertainty.length){st.count=numeric($("tr-n").value);st.seed=numeric($("tr-seed").value)}
    (st.base.models||[]).forEach((m,i)=>Object.keys(m.parameters).forEach(k=>{
       const el=$("tr-model-"+i+"-"+k);if(el)m.parameters[k]=numeric(el.value);
    }));
 }
 async function preview(){
    sync();
    const candidate=structuredClone(st),view=$("m-title").textContent;
    const p=await call("preview",{study:candidate});
    if(!st||view!==$("m-title").textContent)return;
    sync();
    if(JSON.stringify(st)!==JSON.stringify(candidate))throw Error("Inputs changed during preview. Review the updated workload.");
    r=null;top("Review workload","preview");
    body.innerHTML='<h2>'+p.designs+' designs · '+p.trials+' trials · '+e(p.detail)+'</h2><p>'+fmt(p.estimated)+' estimated evaluations in sequence. Largest trial '+fmt(p.largest)+'. Verification runs two additional finer grids separately. Studio restores JSON and ZIP files up to 64 MiB. Use the SDK to review larger results.</p><p>Each run uses the same declared distributions and draws for every design. A saved trade contains compact evidence. Replay a trial for the full study.</p>'+b("tr-run","Run trade",true)+'<h3>Designs</h3>'+p.design_names.map(e).join("<br>");
    const review=document.createElement("details");
    review.className="arch-inspect";
    review.innerHTML="<summary>Base architecture and controlled inputs</summary><div></div>";
    $("tr-run").before(review);
    review.ontoggle=()=>{if(review.open&&review.isConnected&&!review.lastChild.children.length)
      architecture(review.lastChild,{api,study:candidate.base,trade:candidate,detail:candidate.detail,copy:()=>edit(st)})};
    bind("tr-run",()=>job("run",{study:st,preview:p.definition_sha256},accept));
 }
 async function accept(result){
    r=result;st=structuredClone(r.study);reasons.clear();trial=null;
    selected=r.designs.findIndex(d=>d.design===r.selection?.design);
    if(selected<0&&r.review?.baseline){
       selected=r.designs.findIndex(d=>d.design===r.review.baseline);trial=r.review.trial;
    }
    if(selected<0)selected=Math.max(0,r.designs.findIndex(d=>d.classification==="Pareto optimal"));
    if(r.selection){reasons.set(r.selection.design,r.selection.reason);trial=Number(r.selection.index??NaN)}
    other=r.review?.baseline?r.designs.findIndex(d=>d.design===r.review.baseline):Math.max(0,r.designs.findIndex((d,i)=>i!==selected&&d.classification==="Pareto optimal"));
    filter="All";sort="";mode="pareto";provider="designs";
    [axisX,axisY]=[...new Set(Object.keys(st.goals).concat(directions()))];
    await compare();
 }
 function pickDesign(i){
    const changed=i!==selected;
    if(changed)trial=null;
    if(!r.review?.baseline&&i===other&&i!==selected)other=selected;
    selected=i;
    if(changed&&refreshMatrix){
       const matrix=$("tr-matrix"),focus=matrix?.contains(document.activeElement);
       refreshMatrix();
       if(focus)matrix.querySelector('[data-pick="'+i+'"]')?.focus();
       return
    }
    inspect();
    body.querySelectorAll("[data-pick]").forEach(el=>el.setAttribute("aria-pressed",String(+el.dataset.pick===i)));
 }
 function choices(){
    body.querySelectorAll("[data-pick]").forEach(el=>{
      el.onclick=()=>pickDesign(+el.dataset.pick);
      el.onkeydown=ev=>{if(["Enter"," "].includes(ev.key)){ev.preventDefault();el.onclick()}};
    });
    pickDesign(selected);
 }
 const heading=k=>({"compliance_pct":"Joint compliance","Ready by deadline":"Time left at deadline"}[k]||k)+(r.units[k]?" ("+r.units[k]+")":"");
 function inspect(){
    const d=r.designs[selected],second=r.designs[other];
    const trials=r.trials.filter(t=>t.design===d.design);
    if(!trials.some(t=>t.index===trial))trial=trials[0].index;
    $("work-context").textContent=st.base.name+" · "+d.design+" · trial "+trial+" · "+r.verification.status;
    $("tr-inspect").innerHTML='<h3>'+e(d.design)+'</h3>'+status(d)+(d.dominated_by?'<p>Dominated by '+e(d.dominated_by)+'</p>':'')+
      '<p>'+d.passed+' passed · '+d.failed+' failed · '+d.unknown+' unresolved</p>'+
      '<label>Compare against<select id="tr-other">'+options(r.designs.map(x=>x.design),second.design)+'</select></label>'+
      '<div class="m-row">'+b("tr-pin","Pin baseline")+(r.review?.baseline?'<strong>Pinned · '+e(r.review.baseline)+' · trial '+r.review.trial+'</strong> ' + b("tr-reference","Compare with pin"):"")+'</div>'+
      table(["Measure","Selected","Compared","Change","Goal"],directions().map(k=>[e(heading(k)),fmt(d[k]),fmt(second[k]),Number.isFinite(d[k])&&Number.isFinite(second[k])?signed(d[k]-second[k]):"—",e(st.goals[k]||"—")]))+
      '<small>Design values aggregate runs across draws. Trial evidence below is for one draw.</small>'+
      '<div class="m-row">'+b("tr-architecture","Inspect trial inputs")+pick("tr-index","Trial",trials.map(t=>String(t.index)),String(trial))+pick("tr-detail-replay","Replay detail",["full","summary"],st.detail)+b("tr-replay","Replay trial")+'</div><div id="tr-reasons"></div>'+
      '<details><summary>Record engineering selection</summary><p>Record a rationale for this configuration. This does not certify feasibility or change the comparison.</p>'+field("tr-reason","Rationale",reasons.get(d.design)||"","text")+b("tr-select","Save selection")+'</details>';
    bind("tr-pin",async()=>{
       const current=r,selectedTrial=trial;
       const pin=await call("review",{review:{baseline:d.design,trial:selectedTrial}});
       if(r!==current)return;
       r.review=pin;other=r.designs.indexOf(d);inspect();
    });
    bind("tr-reference",()=>{other=r.designs.findIndex(x=>x.design===r.review.baseline);inspect()});
    $("tr-reason").oninput=ev=>reasons.set(d.design,ev.target.value);
    $("tr-other").onchange=ev=>{other=ev.target.selectedIndex;inspect()};
    const evidence=async()=>{
       const id=trial=+$("tr-index").value,t=r.trials[id],host=$("tr-reasons");
       $("work-context").textContent=st.base.name+" · "+d.design+" · trial "+id+" · "+r.verification.status;
       const checks=(await data("requirements")).filter(x=>x.index===id);
       if(!host.isConnected||!$("tr-index")||+$("tr-index").value!==id)return;
       $("tr-reasons").innerHTML=(t.error?'<p class="m-alert">'+e(t.error)+'</p>':"")+
        table(["Requirement","Actual","Margin","Verdict"],checks.map(c=>[e(c.name),fmt(c.actual)+" "+e(c.unit),signed(c.margin),e(c.status)+" "+e(c.reason||"")]))+
        (t.delivered_mb!=null?"<p>Downlinked "+fmt(t.delivered_mb)+" MB</p>":"")+
        (t.minimum_wh!=null?'<p>Min '+fmt(t.minimum_wh)+' Wh · Peak '+fmt(t.peak_mb)+' MB</p>':"")+
        (Object.keys(t.rejections||{}).length?'<details><summary>'+Object.keys(t.rejections).length+' rejections</summary>'+Object.entries(t.rejections).map(([k,v],i)=>e(k+" · "+v)+" "+b("tr-request"+i,"Inspect request inputs")).join("<br>")+'</details>':"");
       const failures=checks.filter(x=>x.status!=="PASS");
       if(failures.length||t.error){
         const tip=Object.keys(t.rejections||{}).length?"Inspect rejected requests, then test the recorded limiting resource.":(t.error?"Resolve the trial error before comparing.":"Inspect the resolved configuration. Change one setting and compare against this trial.");
         host.insertAdjacentHTML("beforeend",'<details><summary>Why? · '+failures.length+' unresolved or failed checks</summary><div class="finding">'+failures.map(x=>'<p>'+e(x.name)+' · '+e(x.op)+' '+fmt(x.limit)+' '+e(x.unit)+' · '+e(x.reason||"Inspect the signed margin above.")+'</p>').join("")+'<p>'+tip+'</p>'+b("tr-experiment","Try a change")+'</div></details>');
         bind("tr-experiment",()=>inspectTrial(null,true));
       }
       if(r.review?.baseline){
         const pin=r.trials[r.review.trial];
         const same=pin.draw===t.draw;
         const matched=(await data("requirements")).filter(x=>x.index===pin.index);
         if(!host.isConnected||+$("tr-index").value!==id)return;
         host.insertAdjacentHTML("beforeend",'<details><summary>Compare impact · trial '+id+' against '+pin.index+'</summary>'+(same?
           table(["Requirement","Pinned","Selected","Change"],checks.map(x=>{
             const ref=matched.find(m=>m.name===x.name&&m.field===x.field&&m.provider===x.provider&&m.unit===x.unit);
             return [e(x.name+" ("+x.unit+")"),fmt(ref?.actual),fmt(x.actual),Number.isFinite(x.actual)&&Number.isFinite(ref?.actual)?signed(x.actual-ref.actual):"—"];
           })):'<p>Different draws. Choose the same draw to isolate the design effect.</p>')+'</details>');
       }
       Object.keys(t.rejections||{}).forEach((key,i)=>bind("tr-request"+i,()=>inspectTrial(key)));
    };
    $("tr-index").onchange=()=>evidence().catch(err=>message(err.message));
    $("tr-index").onchange();
    bind("tr-architecture",()=>inspectTrial());
    bind("tr-replay",()=>job("replay",{index:+$("tr-index").value,detail:$("tr-detail-replay").value},data=>{
      const source=r,index=trial;
      return replay(data,{name:st.base.name,design:d.design,index,back:async()=>{
        r=source;st=structuredClone(r.study);trial=index;selected=r.designs.indexOf(d);filter="All";await compare();
      }});
    }));
    bind("tr-select",()=>job("compare",{selection:{design:d.design,index:String(trial),reason:$("tr-reason").value}},accept));
 }
 async function inspectTrial(request,experiment=false){
    const source=r, index=trial, button=$("tr-architecture");
    if(!button||index===null)throw Error("Choose a visible trial first.");
    const resolved=await call("architecture",{index});
    if(r!==source||trial!==index||!button.isConnected)return;
    top("Trial "+index+" · "+resolved.architecture,"compare");
    stage("Design",resolved.architecture+" · trial "+index);
    body.innerHTML='<div class="m-row">'+b("tr-back","Return to comparison")+'<span>Recorded inputs · '+e(resolved.input_sha256)+'</span></div><div id="trial-architecture"></div>';
    const back=async()=>{r=source;st=structuredClone(source.study);trial=index;
      selected=source.designs.findIndex(d=>d.design===source.trials[index].design);
      await compare()};
    if(experiment)return fork(resolved.study,back,true);
    bind("tr-back",back);
    const panel=architecture($("trial-architecture"),{api,study:resolved.study,trial:resolved,trade:source.study,detail:source.study.detail,
      copy:()=>fork(resolved.study,back)});
    if(request){
      const doc=resolved.study.designs[resolved.architecture];
      const input=doc.engineering?.requests?.[request];
      if(input){
        panel.reveal(input.sensor);
        $("trial-architecture").insertAdjacentHTML("beforebegin",'<p class="m-alert">'+
          e(request+" · "+source.trials[index].rejections[request]+" · Sensor "+input.sensor+" · Target "+input.target)+
          (input.transfer_via?e(" · Transfer via "+input.transfer_via):"")+'</p>');
      }
    }
 }
 function plot(ds,x,y){
    const points=ds.filter(d=>Number.isFinite(d[x])&&Number.isFinite(d[y]));
    if(!points.length)return "<p>No complete pairs for the selected axes. Inspect trial evidence below.</p>";
    const xs=points.map(d=>d[x]),ys=points.map(d=>d[y]);
    const scale=(v,vs)=>Math.max(...vs)===Math.min(...vs) ? 0.5 :(v-Math.min(...vs))/(Math.max(...vs)-Math.min(...vs));
    const positions=new Map();
    const labels=Array.from({length:5},(_,i)=>{
      const tick=vs=>fmt(Math.min(...vs)+i*(Math.max(...vs)-Math.min(...vs))/4);
      return '<line x1="88" x2="612" y1="'+(236-50*i)+'" y2="'+(236-50*i)+'" stroke="#d8e3df"/>'+
        (i===2||Math.min(...xs)!==Math.max(...xs)?'<text x="'+(96+i*126)+'" y="260" text-anchor="middle">'+tick(xs)+'</text>':"")+
        (i===2||Math.min(...ys)!==Math.max(...ys)?'<text x="79" y="'+(240-50*i)+'" text-anchor="end">'+tick(ys)+'</text>':"");
    }).join("");
    return '<svg viewBox="0 0 640 300" role="group" aria-label="Design comparison"><text x="16" y="16">'+e(heading(y))+'</text>'+labels+
       points.map(d=>{
         const px=96+504*scale(d[x],xs),py=236-200*scale(d[y],ys),pos=px+":"+py;
         if(positions.has(pos))return "";
         positions.set(pos,true);
         const i=r.designs.indexOf(d),label=d.design+" · "+heading(x)+" "+d[x]+" · "+heading(y)+" "+d[y]+" · "+d.classification;
         return '<circle cx="'+px+'" cy="'+py+'" r="7" fill="'+colors[d.classification]+'" tabindex="0" role="button" data-pick="'+i+'" aria-label="'+e(label)+'"><title>'+e(label)+'</title></circle>';
       }).join("")+'<text x="350" y="288" text-anchor="middle">'+e(heading(x))+'</text></svg><small>'+points.length+' plotted of '+ds.length+' · missing values excluded · complete pairs · '+positions.size+' distinct positions. Use the table for coincident points. Pareto membership uses all objectives.</small>';
 }
 async function chart(){
    const revision=++chartRevision;
    refreshMatrix=null;
    const area=$("tr-chart"),ds=r.designs.filter(d=>filter==="All"||filter===d.classification);
    if(sort)ds.sort((a,b)=>{
      const left=a[sort],right=b[sort];
      if(left==null||right==null)return Number(left==null)-Number(right==null);
      return (typeof left==="number"&&typeof right==="number"?left-right:String(left).localeCompare(String(right),undefined,{numeric:true}))*(descending?-1:1);
    });
    if(!ds.length){
       $("tr-grid").innerHTML=area.innerHTML="";$("work-context").textContent=st.base.name+" · no matching designs";
       $("tr-inspect").textContent="No matching designs. Change the filter to inspect or replay.";
       return;
    }
    if(!ds.includes(r.designs[selected]))pickDesign(r.designs.indexOf(ds[0]));
    const columns=[...new Set(["design","classification",...Object.keys(st.goals),"compliance_pct"])];
    $("tr-grid").innerHTML=table(columns.map(heading),ds.map(d=>columns.map(k=>k==="design"?'<button data-pick="'+r.designs.indexOf(d)+'">'+e(d.design)+'</button>':k==="classification"?status(d):cell(d[k]))));
    $("tr-grid").querySelectorAll("th").forEach((th,i)=>{
      const k=columns[i];
      th.setAttribute("aria-sort",sort===k?(descending?"descending":"ascending"):"none");
      th.innerHTML=b("tr-sort"+i,heading(k)+(sort===k?(descending?" ↓":" ↑"):""));
      bind("tr-sort"+i,async()=>{descending=sort===k?!descending:false;sort=k;await chart();$("tr-sort"+i)?.focus()});
    });
    choices();
    if(mode==="pareto"){
       area.innerHTML='<div class="m-row">'+pick("tr-x","Horizontal",directions(),axisX)+pick("tr-y","Vertical",directions(),axisY)+'</div>'+plot(ds,axisX,axisY);
       $("tr-x").onchange=ev=>{axisX=ev.target.value;chart()};
       $("tr-y").onchange=ev=>{axisY=ev.target.value;chart()};
    }else if(mode==="sensitivity"){
       const rows=(await data("sensitivity")).filter(x=>ds.some(d=>d.design===x.start||d.design===x.end));
       if(revision!==chartRevision||!area.isConnected)return;
       const metrics=[...new Set(rows.map(x=>x.metric))];
       area.innerHTML='<h3>Paired changes and observed thresholds</h3><p>Adjacent values vary one input at a time. A bracket marks a change in joint feasibility between tested values.</p>'+pick("tr-metric","Response",metrics,metrics[0])+'<div id="tr-bars"></div>';
       const draw=()=>{
         const items=rows.filter(x=>x.metric===$("tr-metric").value&&x.statistic==="paired change"&&x.delta!=null).sort((a,b)=>Math.abs(b.delta)-Math.abs(a.delta));
         const max=Math.abs(items[0]?.delta)||1;
         $("tr-bars").innerHTML=items.slice(0,12).map(x=>'<div class="tr-bar"><span title="'+e(x.start+' → '+x.end)+'">'+e(x.variable)+' '+fmt(x.low)+' → '+fmt(x.high)+(x.threshold_bracket?" · bracket":"")+'</span><div><i style="background:'+(x.delta<0?"#ae501d":"#087263")+';width:'+Math.abs(x.delta)/max*50+'%;left:'+(x.delta<0?50+x.delta/max*50:50)+'%"></i></div>'+fmt(x.delta)+'</div>').join("")+
           '<small>Up to 12 largest paired changes. All rows are available in Data Explorer.</small>'+view(rows.filter(x=>x.statistic==="Spearman"),["start","variable","metric","correlation","samples"]);
       };
       $("tr-metric").onchange=draw;draw();
    }else if(mode==="surface"){
       const axes=st.axes.map(a=>a.name);
       if(axes.length<2)area.innerHTML="<p>Choose at least two grid dimensions to display a response surface.</p>";
       else{
          area.innerHTML='<div class="m-row">'+pick("tr-hx","Columns",axes,axes[0])+pick("tr-hy","Rows",axes,axes[1])+pick("tr-hm","Value",directions(),"compliance_pct")+'</div><div id="tr-matrix"></div>';
          const refresh=refreshMatrix=()=>{
             const x=$("tr-hx").value,y=$("tr-hy").value,k=$("tr-hm").value,ref=r.designs[selected];
             const rows=ds.filter(d=>d.architecture===ref.architecture&&axes.every(key=>key===x||key===y||d[key]===ref[key]));
             const values=key=>st.axes.find(a=>a.name===key).values;
             $("tr-matrix").innerHTML=x===y?"Choose distinct dimensions.":'<p>'+e(ref.architecture)+" · "+e(heading(k))+' · Other variables held at selected values.</p>'+table([e(y+" / "+x),...values(x).map(fmt)],values(y).map(lo=>[fmt(lo),...values(x).map(hi=>{
               const d=rows.find(a=>a[x]===hi&&a[y]===lo);
               return d?'<button style="border-left:6px solid '+colors[d.classification]+'" data-pick="'+r.designs.indexOf(d)+'" aria-label="'+e(d.design+" · "+heading(k)+" "+(d[k]??"missing")+" · "+d.classification)+'" title="'+e(d.design)+'">'+cell(d[k])+'</button>':"—";
             })]));
             choices();
          };
          for(const k of ["tr-hx","tr-hy","tr-hm"])$(k).onchange=refresh;
          refresh();
       }
    }else{
       const stats=(await data("uncertainty")).filter(x=>ds.some(d=>d.design===x.design));
       if(revision!==chartRevision||!area.isConnected)return;
       const bars=ds.map(d=>'<div class="tr-fraction"><button data-pick="'+r.designs.indexOf(d)+'">'+e(d.design)+'</button><meter min="0" max="100" value="'+d.compliance_pct+'" aria-label="Joint compliance"></meter><strong>'+d.passed+' / '+(d.passed+d.failed+d.unknown)+' · '+fmt(d.compliance_pct)+'%</strong></div>').join("");
       area.innerHTML='<h3>Observed distributions</h3>'+bars+st.uncertainty.map(u=>'<p>'+e(u.path+" · "+u.source+" · "+u.applicability)+'</p>').join("")+'<p>Fractions use all planned draws. Percentiles describe available values only.</p>'+view(stats,["design","metric","unit","samples","unresolved","minimum","p05","median","p95","maximum","worst_margin"]);
    }
    choices();
 }
 async function compare(){
    top("Trade study · "+st.base.name,"compare");
    const label={"Pareto optimal":"Pareto",Dominated:"dominated",Infeasible:"infeasible",Undetermined:"undetermined"};
    body.innerHTML='<p class="m-verdict" id="tr-counts">'+Object.keys(colors).map(k=>r.designs.filter(d=>d.classification===k).length+" "+label[k]).join(" · ")+' &nbsp; | &nbsp; Verification '+e(r.verification.status)+'</p>'+
     (r.verification.status==="provisional"?'<p>Provisional comparison. Verify the current limits before relying on the front.</p>':"")+
     (r.verification.status==="inconclusive"?'<p class="m-alert">The comparison changed on finer grids or has missing evidence. Inspect Verify before making a decision.</p>':"")+
     '<p>'+e(st.base.objective)+" "+(st.uncertainty.some(u=>u.illustrative)?"Illustrative uncertainty only. ":"")+(r.selection?e("Recorded choice · "+r.selection.design+" · "+r.selection.reason):"No engineer selection recorded.")+'</p>'+
     '<div class="tr-layout"><section class="m-main"><div class="m-row">'+pick("tr-filter","Show",["All",...Object.keys(colors)],filter)+b("tr-pareto","Pareto")+b("tr-surface","Heatmap")+b("tr-sensitivity","Sensitivity")+b("tr-uncertainty","Uncertainty")+'</div><div id="tr-chart"></div><div id="tr-grid"></div></section><aside class="m-main" id="tr-inspect"></aside></div>'+
     '<section class="m-main"><h3>What changes the feasible set?</h3><p>Reassess stored measurements without rerunning physics. Changed limits or objectives create a new provisional comparison.</p>'+rules("tr-change-")+b("tr-apply","Reassess limits",true)+'</section>';
    if(r.warnings?.length)body.insertAdjacentHTML("afterbegin",'<p class="m-alert">'+e(r.warnings.join(" "))+'</p>');
    const front=r.designs.filter(d=>d.classification==="Pareto optimal");
    $("tr-counts").insertAdjacentHTML("afterend",'<details><summary>Decision summary · '+front.length+' nominal Pareto alternatives</summary><p>'+e(front.map(d=>d.design).join(" · ")||"No feasible alternative confirmed")+'</p><p>'+e(r.verification.status==="verified"&&!r.warnings?.length?"Stable on tested grids. Check the stated assumptions.":"Recommendation withheld pending numerical review.")+'</p><p>Numerical refinement does not establish independent validation.</p></details>');
    if(!r.designs.some(d=>d.classification==="Pareto optimal"))$("tr-counts").insertAdjacentHTML("afterend",'<p>No feasible front. Inspect failed margins and rejected requests before changing limits or expanding the grid.</p>');
    $("tr-filter").onchange=ev=>{filter=ev.target.value;chart()};
    for(const id of ["pareto","surface","sensitivity","uncertainty"])bind("tr-"+id,()=>{mode=id;return chart()});
    bind("tr-apply",()=>job("compare",readRules("tr-change-"),accept));
    if(st.uncertainty.length){
      const needed=Math.ceil(st.count*st.compliance_pct/100);
      $("tr-counts").insertAdjacentHTML("afterend",'<p>Joint requirement · at least '+needed+' of '+st.count+' trials must pass ('+fmt(st.compliance_pct)+'%). Unresolved trials stay in the denominator.</p>');
    }
    await chart();
 }
 async function verify(){
    top("Numerical verification","verify");
    const v=r.verification;
    body.innerHTML='<h2 id="tr-verdict">Comparison · '+e(v.status)+'</h2><p>Repeat all '+r.trials.length+' trials with sampling, event search and tolerance divided by two, then four. This checks numerical stability. No operational accuracy claim follows.</p>'+eventInput(v.minimum_event_s)+b("tr-check","Verify all trials",true)+'<p>'+e(v.scope||"")+'</p>'+
        '<p>'+v.issues.map(e).join("<br>")+'</p><div id="tr-convergence"></div>';
    bind("tr-check",()=>job("verify",eventSettings(),async x=>{r=x;await verify()}));
    if(v.status!=="provisional"||v.issues.length){
      const rows=await data("convergence");
      if(!$("tr-convergence")||r.verification!==v)return;
      const groups=new Map();
      for(const row of rows){
        for(const check of row.checks||[]){
          const key=JSON.stringify([row.index,check.name]);
          if(!groups.has(key))groups.set(key,{row,check,levels:[]});
          groups.get(key).levels[row.level]=check;
        }
      }
      const items=Array.from(groups.values()).map(item=>({...item,changed:item.levels.some(x=>x.status!==item.levels[0]?.status)})).sort((a,b)=>Number(b.changed)-Number(a.changed));
      const area=$("tr-convergence");
      const paint=start=>{
        const page=items.slice(start,start+75);
        const counts=rows.filter(x=>x.level===0).map(x=>[x,rows.find(y=>y.index===x.index&&y.level===1),rows.find(y=>y.index===x.index&&y.level===2)]).filter(([a,b,c])=>a.windows!==b?.windows||a.windows!==c?.windows);
        area.innerHTML=(counts.length?'<h3>Changed contact counts</h3>'+counts.map(([a,b,c])=>'<p>'+e("Trial "+a.index+" · "+a.design+" · "+[a.windows,b?.windows,c?.windows].join(" → ")+" windows")+'</p>').join(""):"")+'<h3>Margin by requirement · '+items.filter(x=>x.changed).length+' changed verdicts</h3><p>Changed verdicts appear first. Choose a trial for the original measurements and Full replay.</p>'+
          table(["Trial","Requirement","Nominal","Half step","Quarter step","Unit"],page.map(({row,check,levels,changed},i)=>[
            b("inspect-trial"+i,"Trial "+row.index),e(check.name)+(changed?" · changed":""),
            ...[0,1,2].map(k=>levels[k]?signed(levels[k].margin)+" "+e(levels[k].status):"—"),e(check.unit)]))+
          (start?b("check-prev","Previous"):"")+(start+75<items.length?b("check-next","Next"):"");
        page.forEach(({row},i)=>bind("inspect-trial"+i,async()=>{
          selected=r.designs.findIndex(d=>d.design===row.design);trial=row.index;filter="All";
          await compare();$("tr-index").focus();
        }));
        bind("check-prev",()=>paint(start-75));bind("check-next",()=>paint(start+75));
      };
      paint(0);
    }
 }
 async function send(format,provider,y="",design=""){
    const res=await fetch("/api/mission/trade/export",{method:"POST",headers:{"Content-Type":"application/json","X-Theatryx":"studio"},body:JSON.stringify({id:r.id,format,provider,y,design})});
    if(!res.ok)throw Error((await res.json()).error);
    download("trade-"+provider+"."+format,await res.blob(),res.headers.get("Content-Type"));
 }
 async function explore(){
    top("Trade data explorer","data");
    body.innerHTML='<div class="m-row">'+pick("tr-provider","Dataset",r.providers,provider)+pick("tr-design","Design",["All",...r.designs.map(d=>d.design)],"All")+pick("tr-format","Export as",formats,"csv")+'<span id="tr-series"></span>'+b("tr-export","Export",true)+'</div><div id="tr-table"></div>';
    let revision=0;
    const refresh=async()=>{
       const ticket=++revision,host=$("tr-table");
       $("tr-export").disabled=true;
       const current=provider=$("tr-provider").value,choice=$("tr-design").value;
       const rows=(await data(current)).filter(x=>choice==="All"||(x.design||x.start)===choice);
       if(!host.isConnected||ticket!==revision)return;
       $("tr-export").disabled=false;
       const names=keys(rows),numeric=names.filter(k=>rows.some(x=>Number.isFinite(x[k])));
       $("tr-series").innerHTML=pick("tr-yfield","Plot field",numeric,numeric[0]);
       let start=0;
       const page=()=>{
         $("tr-table").innerHTML='<p>'+rows.length+' rows · Exports include the entire selection.</p>'+table(names.map(k=>e(heading(k))),rows.slice(start,start+100).map(x=>names.map(k=>cell(x[k]))))+
             (start?b("tr-prev","Previous"):"")+(start+100<rows.length?b("tr-next","Next"):"");
         bind("tr-prev",()=>{start-=100;page()});bind("tr-next",()=>{start+=100;page()});
       };
       page();
    };
    $("tr-provider").onchange=$("tr-design").onchange=()=>refresh().catch(err=>message(err.message));
    bind("tr-export",()=>send($("tr-format").value,provider,$("tr-yfield").value,$("tr-design").value==="All"?"":$("tr-design").value));
    await refresh();
 }
 function navigate(name){
    if(!st)return library();
    if(name==="Design"&&r&&$("tr-architecture"))return inspectTrial();
    if(name==="Define"||name==="Design"){
       if($("tr-name"))return $("tr-name").focus();
       return edit(structuredClone(st));
    }
    if(name==="Analyze")return preview();
    if(!r)throw Error("Review the workload and run this trade first.");
    if(name==="Verify")return verify();
    if(name==="Report")return explore();
    return compare();
 }
 return {library,fromStudy,accept,edit,navigate};
}
