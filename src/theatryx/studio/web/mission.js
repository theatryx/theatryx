import {diagnostics} from "./diagnostics.js";
import {reference,impactView,loadImpact,overview,investigations,changedInputs} from "./findings.js";
import {architecture, scopeSummary,inventory} from "./architecture.js";
import {journey,drafts,eventInput,eventSettings,signed} from "./journey.js";
import {$,esc as e} from "./forms.js";
import {explore,button as b,options,table,fmt,sendFile,formats} from "./explore.js";

import {setupModels, modelEvidence, modelComparison} from "./extensions.js";
import {tradeWorkspace} from "./trades.js";
import {tracked} from "./progress.js";
const tabs=["Summary","Requirements","Performance","Resources","Trade studies","Data Explorer","Verification"];
const badge=x=>'<strong class="m-badge '+e(x)+'">'+e(x)+'</strong>';
const delta=(x,y)=>typeof x==="number"&&typeof y==="number"?(x>y?"+":"")+fmt(x-y):"—";
const limit=m=>e(m.op)+" "+fmt(m.limit)+(m.op==="between"?" and "+fmt(m.upper):"")+" "+e(m.unit);
const field=(id,label,value,type="text")=>'<label>'+e(label)+'<input type="'+type+'" step="any" id="'+id+'" value="'+e(value)+'"></label>';
const list=(id,values,selected)=>'<select id="'+id+'">'+options(values,selected)+'</select>';
const utc=t=>new Date(t).toISOString().slice(11,19);
const colors=["#007565","#a84c06","#285ea4","#743ba2","#aa3358"];

export function workspace(api,download,open,inspect,editor,scenarioView){
 const modal=$("mission"),body=$("m-body");
 let detail="full", readModels=()=>{}, previous=null;
 const recommended=id=>id?.startsWith("regional-")||["regional480","robustness25"].includes(id)?"summary":"full";
 let result,study,index=0,tab=0,panels=[],wide=[],overlay=true,query,library=[],generation=0,job;
 const request=(op,args={})=>api("mission/"+op,args);
 const call=(op,args={})=>request(op,{id:result.id,case:index,...args});
 const message=t=>$("m-error").textContent=t;
 function bind(id,fn){
   if(!$(id))return;
   $(id).onclick=async()=>{message("");try{await fn()}catch(err){message(err.message)}};
 }
 const work=drafts(request),returns=new WeakMap(),experiments=new WeakMap(),proposals=new WeakMap();
 let inTrade=false,parent=null,restoreDraft=null;
 const flow=journey(request,navigate,resume);
 function fullEditor(base){
   return async(name,done,selected)=>{
     work.save();await work.flush();
     modal.close();
     open(structuredClone(base.designs[name]),base.analysis,base.example_id,{
       study:base,name,selected,returnToStudy:(edited,id)=>flow.opening(async()=>{
         const saved=await done(edited,id);
         await work.flush();
         return saved;
       })
     });
   };
 }
 function close(){
   if(modal.querySelector("progress"))return message("Finish or cancel this calculation first.");
   work.leave();modal.close();inTrade=false;
   if(editor())flow.stage("Design",editor().name);else flow.home();
 }
 modal.addEventListener("close",()=>{if(!modal.open){work.leave();inTrade=false;if(!editor())flow.home()}});
 document.addEventListener("keydown",ev=>{
   if(ev.key==="Escape"&&modal.open&&!$("dialog").open){ev.preventDefault();close()}
 });
 async function resume(kind,data,draft=false){
   parent=null;
   if(kind==="trade")return draft?trades.edit(data.data.definition,data):trades.accept(data);
   if(!draft)return load(data);
   study=data.data.definition;detail=data.data.fields["m-detail"]||"full";
   if(data.data.view?.reference)experiments.set(study,data.data.view.reference);
   if(data.data.view?.experiment)proposals.set(study,data.data.view.experiment);
   restoreDraft=data;result=null;await configure();
 }
 async function navigate(name,key){
   if(name==="Home"){
     await work.flush();close();$("home").click();return;
   }
   if(!modal.open&&!editor()){
     study=null;result=null;parent=null;
   }
   if(name==="Question")return example(key,key==="trade"?"trade":"setup");
   if(inTrade)return trades.navigate(name);
   if(name==="Define"||name==="Design"||name==="Analyze"){
     if(!modal.open&&editor()){
       if(name==="Design")return flow.stage(name,editor().name);
       if(name==="Analyze"){
         $("preflight").open=true;$("run").focus();return flow.stage(name,editor().name);
       }
       return $("mission-open").click();
     }
     if(!study){
       if(name==="Design")return $("new").click();
       return $("browse").click();
     }
     if(!$("m-question")||!modal.open)await configure();
     flow.stage(name,study.name);
     if(name==="Analyze"){
       sync();
       const review=$("run-review");
       let p,issue;
       try{p=await request("estimate",{study,detail})}catch(err){issue=err.message}
       if(!review?.isConnected||review!==$("run-review"))return;
       review.hidden=false;
       review.innerHTML='<h3>Before you run</h3><p>'+e(study.objective||study.name)+'</p>'+
          table(["Design","Start UTC","End UTC","Sample (s)","Search (s)","Tolerance (s)"],Object.entries(study.designs).map(([name,design])=>{
            const a=design.analyses[study.analysis],span=a.interval||design.interval;
            return [e(name),e(span.start),e(span.end),a.settings.sample_step_s,a.settings.search_step_s,a.settings.tolerance_s].map(String);
          }))+(issue?'<p class="m-alert">'+e(issue)+'</p>':'<p>'+study.requirements.filter(x=>x.mandatory).length+' mandatory checks · '+study.objectives.length+' ranking goals · '+p.estimated.toLocaleString()+' evaluations.</p>'+
          (p.unavailable.length?'<p class="m-alert">Choose Full for '+e(p.unavailable.join(", "))+'</p>':'<p>Each run creates a new snapshot. Cancellation preserves earlier evidence. Verify before making a selection.</p>'));
       if(p&&!p.unavailable.length){
         review.insertAdjacentHTML("beforeend",b("review-study","Run this study",true));
         bind("review-study",()=>$("m-run").click());
       }
       for(const [i,[design,doc]] of Object.entries(study.designs).entries()){
         review.insertAdjacentHTML("beforeend",'<div class="m-row">'+b("review-input"+i,"Inspect "+design)+scopeSummary(study,doc)+'</div>');
         bind("review-input"+i,()=>{
           flow.stage("Design",study.name);
           $("study-architecture").revealInput(design,study.analysis);
         });
       }
     }
     if(name==="Design")flow.jump($("design-set"));
     const el=$(name==="Analyze"?"run-review":name==="Design"?"design-set":"m-question");
     el?.scrollIntoView({block:"start"});el?.focus();
     return;
   }
   if(!modal.open&&editor()&&scenarioView(name))return flow.stage(name,editor().name);
   if(modal.open&&$("m-question")&&result){
     sync();
     if(JSON.stringify(study)!==JSON.stringify(result.study))throw Error("Inputs changed. Run the working copy or select Original results.");
   }
   if(!result){
     if(modal.open&&study&&$("m-question"))throw Error("Run this definition first, or open a saved snapshot.");
     return history();
   }
   return render({Results:0,Compare:4,Verify:6,Report:5}[name]);
 }
 function show(title,actions=""){
   work.leave();body.onchange=null;inTrade=false;
   if(!modal.open)modal.show();
   flow.stage(title.startsWith("Running")?"Analyze":"Define",study?.name||title);
   $("m-title").tabIndex=-1;$("m-title").textContent=title;$("m-title").focus({preventScroll:true});$("m-actions").innerHTML=actions;$("m-tabs").innerHTML="";
   body.innerHTML="";message("");body.scrollTop=0;
   bind("m-history",history);bind("m-close",close);
 }
 const trades=tradeWorkspace({api,fullEditor,
   fork:async(data,back,experiment=false)=>{
     parent=null;result=null;study=structuredClone(data);detail="full";
     const original=Object.keys(study.designs)[0],label=original.slice(0,125)+" experiment";
     if(experiment){study.designs[label]=structuredClone(study.designs[original]);experiments.set(study,original)}
     returns.set(study,back);
     await configure();
     if(experiment)$("study-architecture").revealInput(label,study.analysis);
     work.save();
   },show,bind,body,download,load,message,work,opening:flow.opening,
   stage:(name,text)=>{inTrade=true;flow.stage(name,text)},
   replay:(data,source)=>load(data,null,source)});
 bind("trade-open",trades.library);
 async function history(){
    show("Mission Results · Saved studies",result?b("m-back","Back to results"):"");
    flow.stage("Results","Saved snapshots");
    bind("m-back",()=>render());
    const {items}=await request("list");
    body.innerHTML='<h2>Study snapshots</h2><p>Open a completed run with its original definitions, inputs and evidence.</p>'+items.map((x,i)=>'<button id="m-open-'+i+'" class="chooser">'+e(x.name)+'<small>'+e(x.created)+'</small></button>').join("")+(items.length?"":"Run a study to create the first snapshot.");
    items.forEach((x,i)=>bind("m-open-"+i,async()=>load(await request("open",{id:x.id}))));
 }
 async function load(data,prior=null,source=null){
    parent=source;
    previous=prior;
    detail=data.cases[0].detail||"full";
    result=data;study=structuredClone(data.study);panels=[...study.dashboard.panels];wide=[];overlay=true;
    index=study.example_id==="image"&&result.cases.length>1?1:study.models?.length?0:Math.min(1,result.cases.length-1);query={provider:"coverage"};
    if(data.review?.candidate)index=data.cases.findIndex(c=>c.name===data.review.candidate);
    library=(await request("templates")).items;
    await render(0);
 }
 async function run(){
   if(job)throw Error("A study is already running.");
   job=true;
   const activeDesign=$("study-architecture")?.architectureView?.().name;
   show("Running study");
   body.innerHTML='<h2>'+e(study.name)+'</h2><p>'+e(detail)+' · Evaluating '+Object.keys(study.designs).length+' design(s)</p>';
   const host=document.createElement("div");body.append(host);
   try{
     const baseline=experiments.get(study);
     const data=await tracked(api,"mission/run",{study,detail,baseline,experiment:proposals.get(study)},host);
     if(modal.open&&host.isConnected){
       await load(data,result);
       const i=data.cases.findIndex(c=>c.name===activeDesign);
       if(baseline&&i>=0&&index!==i){index=i;await render(4)}
     }
   }catch(err){if(modal.open){await configure();message(err.message)}}
   finally{job=null}
 }
 async function example(id,mode){
   $("dialog").close();
   if(mode==="trade")return trades.library();
   show("Loading study");
   try{
     result=null;detail=recommended(id);
     parent=null;
     if(mode==="preview")return await load(await request("preview",{id}));
     study=await request("definition",{id});
     if(mode==="run")await run();else {
       await configure();
       if(mode==="design"&&modal.open)await navigate("Design");
     }
   }catch(err){message(err.message)}
 }
 async function current(doc,analysis,exampleId,origin){
   if(origin?.returnToStudy)return origin.returnToStudy(doc,analysis);
   if(origin && origin.study.analysis===analysis){
     result=null;study=structuredClone(origin.study);study.designs[origin.name]=doc;return configure();
   }
   if(!analysis)throw Error("Select an analysis first.");
   const active=exampleId?await request("definition",{id:exampleId}):null;
   result=null;parent=null;detail=$("detail").value;
   study={...active,name:doc.name,objective:active?.objective||"",analysis,designs:active?.designs.Baseline&&exampleId!=="robustness25"&&JSON.stringify(doc)!==JSON.stringify(active.designs.Baseline)?{Baseline:active.designs.Baseline,"Current design":doc}:{"Current design":doc},requirements:active?.requirements||[],objectives:active?.objectives||[],dashboard:active?.dashboard||{version:"1",panels:["requirements","windows","timeline","gaps"]}};
   await configure();
   if(active?.designs?.Alternative&&$("design-set")){
     $("design-set").insertAdjacentHTML("afterend",'<p class="m-alert">This setup uses your current editor inputs. The guided alternative is available separately. '+b("guided-designs","Use guided designs")+'</p>');
     bind("guided-designs",()=>example(exampleId,"setup"));
   }
 }
 function sync(){
    readModels();
    for(const input of body.querySelectorAll('input[type="number"]')){
       if(input.closest("#new-measure"))continue;
       if(input.id.endsWith("upper")&&$(input.id.slice(0,-5)+"op").value!=="between")continue;
       if(!input.value||!Number.isFinite(+input.value))throw Error("Enter a numeric value for "+input.parentElement.textContent);
    }
    study.name=$("m-name").value;study.objective=$("m-question").value;study.goal=$("m-goal").value;
    for(const key of ["requirements","objectives"])study[key].forEach((m,i)=>{
       const id=key+i;
       m.name=$(id+"name").value;
       if(key==="objectives")m.direction=$(id+"dir").value;
       else {m.op=$(id+"op").value;m.limit=+$(id+"limit").value;m.upper=m.op==="between"?+$(id+"upper").value:null;m.mandatory=$(id+"must").checked}
    });
    if(study.sweep){study.sweep.seed=+$("m-seed").value;study.sweep.count=+$("m-count").value;
       study.sweep.variables[0].low=+$("m-low").value;study.sweep.variables[0].high=+$("m-high").value}
 }
 async function configure(){
   show("Mission · Study setup",(result?b("m-back","Original results"):"")+b("m-save","Save definition")+b("m-run","Run study",true));
   bind("m-back",()=>load(result));
   if(returns.has(study)){
     const back=returns.get(study);
     $("m-actions").insertAdjacentHTML("afterbegin",b("fork-back","Return to trade"));
     bind("fork-back",async()=>{work.save();await work.flush();await back()});
   }
   $("m-actions").insertAdjacentHTML("afterbegin",b("m-demo","Fidelity studies"));
   $("m-actions").insertAdjacentHTML("afterbegin",b("m-grid","Explore trade"));
   bind("m-grid",()=>{sync();return trades.fromStudy(study,detail)});
   bind("m-demo",()=>{
     show("Engineering fidelity · synthetic studies",b("m-return","Back to setup"));
     bind("m-return",configure);
     body.innerHTML="<h2>Image to analyst deadline</h2><p>Compare two cameras and two ground stations. Add the trusted processing model and its readiness requirement to evaluate the analyst deadline.</p>"+b("image","Compare four designs",true)+"<h2>Regional mission sizing</h2><p>Run each 480-pair day separately in Summary. Compare the saved deliveries, reserve and storage limits.</p>"+["base","storage","power","both"].map((k,i)=>b("regional-"+k,["15 Wh / 100 MB","15 Wh / 150 MB","20 Wh / 100 MB","20 Wh / 150 MB"][i])).join(" ");
     for(const id of ["image","regional-base","regional-storage","regional-power","regional-both"])bind(id,()=>example(id,"setup"));
   });
   const holder=$("m-run");holder.disabled=true;
   const catalog=(await request("models")).items;
   const {runs,scenarios}=await request("sources"),sources=[...runs.map(r=>({...r,kind:"run"})),...scenarios.map(r=>({...r,kind:"scenario"}))];
   if(!holder.isConnected||!modal.open)return;
   function rules(key){
     return study[key].map((m,i)=>{
       const id=key+i,unit=m.query.statistic==="compliance_pct"?"%":m.query.units?.[m.field]||result?.cases[index].providers.find(x=>x.id===m.query.provider)?.fields[m.field]||({percent:"%",passes:"passes"}[m.field]||"");
       return '<div class="m-rule"><div class="m-row">'+field(id+"name","Name",m.name)+
        (key==="requirements"?'<label>Condition'+list(id+"op",[">=","<=","=","between"],m.op)+'</label>'+field(id+"limit","Limit "+unit,m.limit,"number")+field(id+"upper","Upper if range",m.upper,"number")+'<label class="m-inline"><input type="checkbox" id="'+id+'must" '+(m.mandatory?'checked':'')+'> Mandatory</label>':'<label>Direction'+list(id+"dir",["min","max"],m.direction)+'</label>'+b(id+"up","Move earlier"))+b(id+"del","Remove")+'</div><small>'+e([m.query.provider,m.field,m.query.statistic||"raw",JSON.stringify(m.query.where||{})].join(" · "))+'</small></div>';
     }).join("");
   }
   body.innerHTML=(result?'<p class="m-alert">Working copy · Original results describe the saved inputs only. Rerun after edits.</p>':"")+'<div class="m-row">'+field("m-name","Study name",study.name)+field("m-question","Engineering question",study.objective)+'<label>Scheduler'+list("m-goal",["priority","count","deadline","coverage","energy","delivery","manual"],study.goal)+'</label></div>'+
   '<div class="m-row"><label>Result detail'+list("m-detail",["full","summary"],detail)+'</label><span>Summary omits sample, platform state and relative geometry tables.</span></div><p id="m-work" role="status" tabindex="-1"></p><section class="m-main" id="run-review" tabindex="-1" hidden></section>'+
   '<h3 id="design-set" tabindex="-1">Designs · '+e(study.analysis)+'</h3><p>'+e(study.change)+'</p><div id="study-architecture"></div><details><summary>Manage designs and sources</summary>'+Object.entries(study.designs).map(([name,d],i)=>'<div class="m-row"><strong>'+e(name)+'</strong> '+e(d.name)+' · model '+e(d.model_version)+' · '+e(d.interval.start)+' — '+e(d.interval.end)+b("m-edit"+i,"Open editable copy")+b("m-remove"+i,"Remove")+'</div>').join("")+
   '<div class="m-row"><label>Add design<select id="m-source"><option value="">Current editor</option>'+sources.map((s,i)=>'<option value="'+i+'">'+e(s.kind+" · "+s.name)+'</option>').join("")+'</select></label>'+field("m-label","Design name","Design "+(Object.keys(study.designs).length+1))+b("m-source-add","Add copy")+'</div></details>'+
   (study.sweep?'<h3>Campaign · '+e(study.sweep.variables[0].path)+'</h3><div class="m-row">'+field("m-seed","Seed",study.sweep.seed,"number")+field("m-count","Trials",study.sweep.count,"number")+field("m-low","Low",study.sweep.variables[0].low,"number")+field("m-high","High",study.sweep.variables[0].high,"number")+'</div>':"")+
   '<div id="m-models"></div><h3>Requirements</h3><p>Example thresholds are illustrative. Uncheck Mandatory to track a limit as advisory. Decision checks require evidence for all selected objects. Explore other measures in Data Explorer.</p><div id="new-measure"></div>'+rules("requirements")+
   '<h3>Ranking goals · first goal wins, later goals break ties</h3>'+rules("objectives")+
   '<div class="m-row"><label>Load saved definition<input type="file" id="m-file" accept=".json"></label></div>';
   const metrics=[
     ["coverage","percent","min","%"],["coverage","longest_gap_seconds","max","min"],
     ["coverage","covered_seconds","min","s"],["windows","duration_s","count","windows"],
     ["windows","duration_s","sum","s"],["planning","delivered_mb","raw","MB"],
     ["resources","battery_wh","min","Wh"],["resources","storage_mb","max","MB"]
   ];
   $("new-measure").innerHTML='<details><summary>Add a decision measure</summary><div class="m-row"><label>Measure'+list("measure-source",metrics.map(([p,f,s,u])=>p+" · "+s+" "+f+" ("+u+")"))+'</label>'+field("measure-name","Name","")+'<label>Use as'+list("measure-kind",["Requirement","Minimize","Maximize"])+'</label><label>Relation'+list("measure-op",[">=","<=","="])+'</label>'+field("measure-limit","Limit in displayed unit","","number")+b("measure-add","Add measure")+'</div><small>Across all objects in each design. Use Data Explorer to restrict the scope.</small></details>';
   bind("measure-add",async()=>{
      sync();
      const [provider,field,statistic,unit]=metrics[$("measure-source").selectedIndex];
      const name=$("measure-name").value.trim(),kind=$("measure-kind").value;
      const measure={name,field,query:{provider,field,statistic,units:unit==="min"?{[field]:"min"}:{}}};
      if(!name)throw Error("Enter a measurement name.");
      const candidate=structuredClone(study);
      if(kind==="Requirement"){
        const limit=$("measure-limit").valueAsNumber;
        if(!Number.isFinite(limit))throw Error("Set an explicit limit.");
        candidate.requirements.push({...measure,op:$("measure-op").value,limit,mandatory:true});
      }else candidate.objectives.push({...measure,direction:kind==="Minimize"?"min":"max"});
      const checked=await request("validate",{study:candidate});
      await request("estimate",{study:checked,detail});
      study=checked;await configure();work.save();
   });
   readModels=setupModels(study,catalog,bind,sync,configure);
   const base=study;
   const panel=architecture($("study-architecture"),{
     study,api,detail,sync,experiment:proposals.get(base),reference:experiments.get(base),full:fullEditor(base),view:restoreDraft?.data.view,
     save:async()=>{
       study=base;
       await configure();
       const saved=work.save();
       flow.stage("Design",study.name);
       $("design-set").scrollIntoView({block:"start"});
       $("design-set").focus({preventScroll:true});
       return saved;
     }
   });
   const referenceName=experiments.get(study);
   if(referenceName){
     $("design-set").insertAdjacentHTML("afterend",'<section class="decision"><div class="m-row"><b>Baseline protected · '+e(referenceName)+'</b>'+b("m-unpin","Release pin")+'</div>Rerun required. Original evidence stays available.'+Object.entries(study.designs).filter(([n])=>n!==referenceName).map(([n,d])=>'<div><b>'+e(n)+'</b>'+changedInputs(study.designs[referenceName],d)+'</div>').join("")+'</section>');
     bind("m-unpin",async()=>{sync();experiments.delete(study);proposals.delete(study);await configure();work.save()});
   }
   const proposed=proposals.get(study);
   if(proposed){
     holder.textContent="Run experiment";
     $("design-set").insertAdjacentHTML("beforebegin",'<div class="eng-links"><b>'+e(proposed.action)+'</b> · '+e(proposed.requirement)+'<p>'+e(proposed.evidence)+'</p><small>Review the input differences and workload. No improvement is assumed.</small></div>');
   }
   work.track("study",study,restoreDraft);restoreDraft=null;
   let revision=0;
   const estimate=async()=>{
     const ticket=++revision;
     const target=$("m-work");
     detail=$("m-detail").value;
     try{
       sync();
       const p=await request("estimate",{study,detail});
       if(ticket!==revision)return;
       target.textContent=p.pair_count+" design pairs · "+p.variants+" variants · "+p.estimated.toLocaleString()+" evaluations · "+p.retained_samples.toLocaleString()+" retained samples"+(p.unavailable.length?". Requires Full — "+p.unavailable.join(", "):"");
     }catch(err){if(ticket===revision)target.textContent=err.message}
   };
   body.onchange=ev=>{if(ev.target.closest(".architecture"))return;if($("m-question")&&modal.open){$("run-review").hidden=true;estimate()}};

   await estimate();
   if(!holder.isConnected||!modal.open)return;
   bind("m-save",()=>{sync();download("study.json",JSON.stringify(study,null,2),"application/json")});
   $("m-file").onchange=async()=>{try{study=await request("validate",{study:JSON.parse(await $("m-file").files[0].text())});await configure()}catch(err){message(err.message)}};
   holder.disabled=false;
   bind("m-run",async()=>{sync();
     if(proposed&&(!study.designs[proposed.source]||!study.designs[proposed.design]))throw Error("Restore the source and candidate or release the experiment pin.");
     const p=await request("estimate",{study,detail});
     if(p.unavailable.length)throw Error("Choose Full for "+p.unavailable.join(", "));
     if(holder.isConnected&&modal.open)await run()});
   for(const key of ["requirements","objectives"])study[key].forEach((m,i)=>{
      bind(key+i+"del",()=>{sync();study[key].splice(i,1);return configure().then(work.save)});
      bind(key+i+"up",()=>{sync();if(i)study[key].splice(i-1,0,...study[key].splice(i,1));return configure().then(work.save)});
   });
   Object.keys(study.designs).forEach((name,i)=>{
      bind("m-edit"+i,()=>{sync();return fullEditor(base)(name,(doc,id)=>panel.commit({...base.designs,[name]:doc},name,id,"return"))});
      bind("m-remove"+i,async()=>{const next={...study.designs};delete next[name];return panel.commit(next,Object.keys(next)[0])});
   });
   bind("m-source-add",async()=>{
      sync();const name=$("m-label").value.trim(),s=sources[$("m-source").value];
      if(!name||name in study.designs)throw Error("Enter a unique design name.");
      const d=s?(await request("source",s)).scenario:editor();
      if(!d?.analyses[study.analysis])throw Error("Choose a design containing "+study.analysis);
      await panel.commit({...study.designs,[name]:structuredClone(d)},name);
   });
 }
 function evidence(q){query=q;return render(5)}
 async function point(i,row){
    if(!result.id)return message("Run the study to inspect a sample on the map.");
    const report=await call("report",{case:i});
    modal.close();inspect(report,row.time||row.start,row.sensor,row.target||row.platform);
 }
 function checks(c){
   return table(["Requirement","Actual","Limit","Margin","Result","Evidence"],c.checks.map((m,i)=>[
     e(m.name)+(m.mandatory?"":" · advisory"),fmt(m.actual)+" "+e(m.unit),limit(m),signed(m.margin)+" "+e(m.unit),badge(m.status),e(m.reason)+(result.id?b("m-evidence"+i,"View "+m.provider):e(m.provider))
   ]))+(c.checks.length?"":"<p>No requirements declared. Use Data Explorer to add a measure.</p>");
 }
 function compare(){
    const base=reference(result),c=result.cases[index];
    if(result.id)return impactView(result,c);
    const rows=c.checks.map((m,i)=>[e(m.name)+" "+e(m.unit),fmt(base.checks[i].actual),fmt(m.actual),delta(m.actual,base.checks[i].actual),limit(m),badge(m.status),signed(m.margin)]);
    for(const v of c.coverage){
       const a=base.coverage.find(r=>r.target===v.target);
       if(!a)continue;
       for(const [k,label,scale] of [["passes","passes",1],["covered_seconds","access (min)",60],["longest_gap_seconds","longest gap (min)",60]]){
          if(c.checks.some(m=>m.field===k))continue;
          rows.push([e(v.target)+" "+label,fmt(a[k]/scale),fmt(v[k]/scale),delta(v[k]/scale,a[k]/scale),"—","—","—"]);
       }
    }
    return table(["Measure",base.name,c.name,"Change","Required","Verdict","Margin"],rows);
 }
 function conclusion(c){
    if(result.warnings?.length)return "Decision withheld. Review the measurement definitions.";
    if(result.verification&&result.verification.status!=="verified")return "Recommendation withheld. Inspect Verification.";
    if(result.cases.length>1)return (result.verification?"":"Nominal · ")+result.conclusion;
    if(study.sweep && c.trials?.length){
       const rule=study.requirements.find(m=>m.query.provider==="campaign" && m.query.statistic==="compliance_pct");
       if(rule && !rule.query.derived?.length && !Object.keys(rule.query.where||{}).length){
          const values=c.trials.map(t=>t.metrics[rule.field]);
          if(values.every(v=>typeof v==="number")){
             const count=values.filter(v=>v>=rule.query.threshold).length;
             const metric=rule.field==="deliveries_complete"?"complete deliveries":rule.field;
             return count+" of "+values.length+" trials reached "+fmt(rule.query.threshold)+" "+metric+".";
          }
       }
    }
    const totals=c.totals[0];
    if(totals?.collected_mb>0)return fmt(totals.delivered_mb)+" MB delivered from "+fmt(totals.collected_mb)+" MB collected.";
    return c.status==="UNASSESSED"?"Run complete. No requirements were configured.":result.conclusion;
 }
 function summary(c){
    const base=reference(result),a=base.coverage[0],z=c.coverage.find(v=>v.target===a?.target);
    const difference=base===result.cases[0]&&c.changes?.find(r=>r.target===z?.target);
    const change=!result.id&&index&&z?'<p><b>'+e(z.target)+'</b> · '+delta(z.passes,a.passes)+' combined passes · '+delta(z.covered_seconds/60,a.covered_seconds/60)+' min access · '+delta(z.longest_gap_seconds/60,a.longest_gap_seconds/60)+' min longest blackout</p>':"";
    const blockers=c.checks.filter(m=>m.mandatory&&m.status!=="PASS");
    return '<div class="m-verdict">'+e(c.name)+' '+badge(c.status)+' · <strong>'+e(conclusion(c))+'</strong>'+change+(blockers.length?'<p>Blocking limits · '+blockers.map(m=>e(m.name)).join(", ")+'</p>':"")+'</div><h2>'+e(study.objective||study.name)+'</h2><p>'+e(study.change)+'</p>'+(base!==c?compare():checks(c))+modelEvidence(c)+modelComparison(c,previous?.cases.find(x=>x.name===c.name))+
      (difference?'<p>'+e(difference.target)+' · '+fmt(difference.gained_seconds/60)+' min gained · '+fmt(difference.lost_seconds/60)+' min lost relative to '+e(base.name)+'</p>':"")+
      (base===result.cases[0]&&c.modified?.length?'<details><summary>What changed ('+c.modified.length+')</summary><pre>'+e(c.modified.join("\n"))+'</pre></details>':"")+
      '<div class="m-row">'+b("m-performance","See performance")+(study.sweep?b("m-trades","Inspect trials"):result.cases.length>1?b("m-trades","Compare designs"):"")+(result.id?b("m-data","Explore data"):"")+'</div>'+
      (study.sweep?'<p>Seed '+e(study.sweep.seed)+' · '+e(study.sweep.count)+' trials · '+e(c.failures)+' calculation failures</p><details><summary>Varied inputs</summary><ul>'+study.sweep.variables.map(v=>'<li><code>'+e(v.path)+'</code> · '+e(v.choices?.join(", ")??(v.low+" to "+v.high))+'</li>').join("")+'</ul></details>':"")+
      '<details><summary>Inputs and assumptions</summary><p>Access means the union of usable observation windows per target, including boundary gaps. It does not imply acquisition or delivery. Sampled events may miss short passes. Example thresholds are illustrative.</p><pre>'+e(JSON.stringify({inputs:c.inputs,model:study.designs[c.name].model_version,analysis:study.designs[c.name].analyses[study.analysis]},null,2))+'</pre></details>';
 }
 function plot(node,sets,key,unit="",threshold=null){
   const data=sets.flatMap(s=>s.rows),timed=data.some(r=>r.time||r.start);
   if(!data.length){node.textContent="No events or samples for this selection.";return}
   let zoom=1,pan=0;
   const value=(r,i)=>timed?Date.parse(r.time||r.start):i;
   const axis=sets.flatMap(s=>s.rows.flatMap((r,i)=>[value(r,i),r.end?Date.parse(r.end):value(r,i)])).filter(Number.isFinite);
   const span=study.designs[result.cases[index].name],interval=span.analyses[study.analysis].interval||span.interval;
   let xmin=Math.min(...axis),xmax=Math.max(...axis);
   if(timed&&tab!==5){xmin=Date.parse(interval.start);xmax=Date.parse(interval.end)}
   const values=data.map(r=>r[key]).filter(Number.isFinite);
   if(key&&!values.length){node.textContent="No numeric values for this selection.";return}
   const lanes=[...new Set(sets.flatMap(s=>s.rows.map(r=>s.name+" "+(r.sensor||r.target||""))))];
   const lo=key?Math.min(0,...values,threshold??0):0,hi=key?Math.max(...values,threshold??0):lanes.length;
   const y=v=>185-(v-lo)/(hi-lo||1)*155;
   function paint(){
      const width=(xmax-xmin||1)/zoom,start=xmin+pan*(xmax-xmin-width),x=v=>125+(v-start)/width*630;
      let svg='<svg viewBox="0 0 780 224" role="img" aria-label="Performance graph"><path d="M125 22V190H755" stroke="#9bb0a9" fill="none"/>';
      for(let i=0;i<=4;i++){
        const t=start+width*i/4;
        svg+='<text x="'+x(t)+'" y="210" text-anchor="middle">'+(timed?utc(t):fmt(1+t))+'</text>';
      }
      if(key){
        for(const n of [lo,hi])svg+='<text x="115" y="'+y(n)+'" text-anchor="end">'+fmt(n)+' '+e(unit)+'</text>';
        if(Number.isFinite(threshold))svg+='<path d="M125 '+y(threshold)+'H755" stroke="#ac3820" stroke-dasharray="6 3"/><text x="460" y="'+(y(threshold)-5)+'">Limit '+fmt(threshold)+'</text>';
      }else lanes.forEach((l,i)=>svg+='<text font-size="12" x="120" text-anchor="end" y="'+(y(i+.5)+4)+'">'+e(l.replace(/^Alternative /,"Alt · ").replace(/^Baseline /,"Base · ").slice(0,19))+'<title>'+e(l)+'</title></text>');
      const pointers=[];
      sets.forEach((s,j)=>{
        const grouped=new Map();
        s.rows.forEach((r,i)=>{
           const a=x(value(r,i)),end=x(Date.parse(r.end||r.stop)),v=r[key];
           if(a>756||(a<124&&(!Number.isFinite(end)||end<125))||(key&&!Number.isFinite(v)))return;
           const lane=s.name+" "+(r.sensor||r.target||""),h=y(key?v:lanes.indexOf(lane)+.5);
           const title=[s.name,r.time||r.start,r.sensor,r.target,key?fmt(v)+" "+unit:fmt(r.duration_s)+" s"].filter(Boolean).join(" · ");
           const p=pointers.push({i:s.i,r,title})-1,color=colors[j%colors.length];
           const mark=key?'<circle cx="'+a+'" cy="'+h+'" r="3"':'<rect x="'+Math.max(a,125)+'" y="'+(h-6)+'" width="'+Math.max(2,Math.min(end,755)-Math.max(a,125))+'" height="12"';
           svg+=mark+' fill="'+color+'" data-point="'+p+'"><title>'+e(title)+'</title></'+(key?'circle':'rect')+'>';
           if(key&&timed&&key!=="sample_m"){
              const id=JSON.stringify([r.sensor,r.target,r.platform]);
              if(!grouped.has(id))grouped.set(id,[]);
              grouped.get(id).push(a+","+h);
           }
        });
        for(const pts of grouped.values())svg+='<polyline points="'+pts.join(" ")+'" stroke="'+colors[j%colors.length]+'" fill="none" stroke-width="1.5" pointer-events="none"/>';
      });
      node.innerHTML='<div class="m-row">'+sets.map((s,j)=>'<b style="color:'+colors[j%colors.length]+'">'+e(s.name)+'</b>').join(" ")+
        '<button title="Zoom in">+</button><button title="Zoom out">−</button><input type="range" aria-label="Pan" min="0" max="100" value="'+(pan*100)+'"></div>'+svg+'</svg><small>'+(timed?"UTC · Hover for values. Select an event to inspect it on the map.":"Rows in query order")+'</small>';
      const [plus,minus]=node.querySelectorAll("button");
      plus.onclick=()=>{zoom=Math.min(64,zoom*2);paint()};minus.onclick=()=>{zoom=Math.max(1,zoom/2);paint()};
      node.querySelector("input").onchange=ev=>{pan=ev.target.value/100;paint()};
      for(const mark of node.querySelectorAll("[data-point]")){
         const {i,r,title}=pointers[mark.dataset.point];
         mark.onmouseenter=()=>node.querySelector("small").textContent=title;
         if(timed)mark.onclick=()=>point(i,r).catch(err=>message(err.message));
      }
   }
   paint();
 }
 async function dashboard(c,resources,ticket){
   const pinned=result.cases.indexOf(reference(result));
   const names=resources?["planning","tasks","resources:battery_wh","resources:storage_mb","resources:load_w","resources:generation_w","rejections","delivery"]:panels;
   const available=c.providers.flatMap(p=>p.id.startsWith("model.")||["samples","state","relative","resources","campaign"].includes(p.id)?Object.keys(p.types).filter(k=>p.types[k]==="number").map(k=>p.id+":"+k):[p.id]);
   const templates=library.filter(x=>x.dashboard);
   body.innerHTML=(!resources&&result.id?'<div class="m-row">'+list("m-new-panel",available)+b("m-plus","Add plot")+b("m-reset","Reset")+field("m-template","Template name",study.name)+b("m-save-template","Save dashboard")+(templates.length?list("m-template-list",templates.map(x=>x.name))+b("m-load","Load"):"")+'</div>':"")+
    (index!==pinned?'<label class="m-inline"><input type="checkbox" id="m-overlay" '+(overlay?'checked':'')+'> Overlay baseline</label>':"")+
    '<div class="m-grid" id="m-panels">Loading evidence…</div>';
   if(index!==pinned)$("m-overlay").onchange=()=>{overlay=!overlay;render().catch(err=>message(err.message))};
   bind("m-plus",()=>{if(panels.length>=32)throw Error("Limit of 32 panels");panels.push($("m-new-panel").value);return render()});
   bind("m-reset",()=>{panels=[...study.dashboard.panels];wide=[];return render()});
   bind("m-save-template",async()=>{await save({name:$("m-template").value,dashboard:{version:"1",panels},wide});await render();message("Dashboard saved.")});
   bind("m-load",()=>{const t=templates[$("m-template-list").selectedIndex];panels=[...t.dashboard.panels];wide=[...t.wide];return render()});
   let plots=result.plots;
   if(result.id)plots=(await call("plots",{panels:names})).plots;
   if(ticket!==generation)return;
   const grid=$("m-panels");grid.innerHTML="";
   names.forEach((name,j)=>{
      const [id,field]=name.split(":"),p=c.providers.find(x=>x.id===id),panel=document.createElement("section");
      if(!p)return;
      const selection=overlay&&index!==pinned?[pinned,index]:[index];
      const sets=selection.map(i=>({i,name:result.cases[i].name,...(plots[i][name]||{rows:[],total:0})}));
      if(resources&&!sets.some(s=>s.total))return;
      panel.className=wide.includes(j)?"m-wide":"";
      panel.innerHTML='<div class="m-row"><h3>'+e(p.name)+(field?" · "+e(field):"")+'</h3>'+(result.id?b("m-inspect"+j,"Data")+(resources?"":b("m-up"+j,"↑")+b("m-size"+j,"Resize")+b("m-drop"+j,"Remove")):"")+'</div><div class="m-chart"></div>'+(sets.some(s=>s.rows.length<s.total)?'<small>Plot sampled for display. Open Data for full output.</small>':"");
      grid.append(panel);
      const node=panel.querySelector(".m-chart");
      if(field==="sample_m")panel.querySelector("h3").textContent+=" · observable samples";
      bind("m-inspect"+j,()=>evidence({provider:id,field}));
      bind("m-up"+j,()=>{if(j)panels.splice(j-1,0,...panels.splice(j,1));return render()});
      bind("m-size"+j,()=>{wide=wide.includes(j)?wide.filter(n=>n!==j):[...wide,j];panel.classList.toggle("m-wide")});
      bind("m-drop"+j,()=>{panels.splice(j,1);return render()});
      if(id==="requirements"){
         node.innerHTML=c.checks.map((m,i)=>{
           const top=Math.max(1,m.limit,...sets.map(s=>result.cases[s.i].checks[i].actual||0));
           return '<b>'+e(m.name)+' · '+limit(m)+'</b>'+sets.map((s,k)=>{
             const actual=result.cases[s.i].checks[i].actual;
             return '<div class="m-bar">'+e(s.name)+'<div><span style="left:'+Math.max(0,m.limit/top*100)+'%"></span><div style="width:'+Math.max(0,actual/top*100)+'%;background:'+colors[k]+'"></div></div>'+fmt(actual)+'</div>';
           }).join("");
         }).join("");
      }else if(["windows","geometric","union","gaps","tasks"].includes(id)&&sets.every(s=>s.rows.every(r=>r.start&&(r.end||r.stop))))plot(node,sets,null);
      else if(field||id==="timeline"){
         const y=field||"cumulative_s",req=c.checks.find(m=>m.provider===id&&m.field===y&&m.unit===p.fields[y]);
         const thresholds=new Set(sets.flatMap(s=>s.rows.map(r=>{
           const profile=result.study.designs[s.name]?.engineering?.platforms?.[r.platform];
           return y==="battery_wh"?profile?.power?.reserve_wh:y==="storage_mb"?profile?.storage?.capacity_mb:null;
         })).filter(Number.isFinite));
         plot(node,sets,y,p.fields[y],req?.limit??(thresholds.size===1?[...thresholds][0]:undefined));
      }else{
         const keys=Object.keys(p.types);
         node.innerHTML=sets.map(s=>'<b>'+e(s.name)+'</b>'+table(keys,s.rows.slice(0,50).map(r=>keys.map(k=>fmt(r[k]))))).join("");
      }
   });
   if(!grid.children.length)grid.textContent=resources?"No resource or task model in this snapshot. Try Power, Storage or Delivery.":"Add a plot or reset the dashboard.";
 }
 async function save(item){library=(await request("save",{item})).items}
 function verification(c){
   const v=result.verification;
   if(!result.id){body.innerHTML="<p>Run this study to create a snapshot before verifying it.</p>";return}
   body.innerHTML='<h2>Engineering Verification · '+e(v?.status||"Provisional")+'</h2>'+
     '<p>Compare two finer time grids. Each pass halves sampling, search and boundary tolerance. Large runs process geometry in batches before scheduling all pairs together.</p>'+
     '<p>Estimated work · '+(Object.values(result.study.designs).length*2)+' additional design runs plus focused checks for changed contacts.</p>'+
     eventInput(v?.environment?.minimum_event_s)+'<div class="m-row">'+b("m-verify" ,"Verify results",true)+b("m-snapshot","Save input snapshot")+b("m-import-check","Import comparison")+(v?b("m-save-check","Export report"):"")+'</div>'+
     '<input id="m-check-file" type="file" hidden accept=".json"><div id="m-check-progress"></div>'+
     '<details><summary>Compare with local STK 12</summary><p>Save input snapshot. In a licensed environment with the STK Python API, run this command and import the resulting report. Enable the same trusted processing package if used.</p><code>theatryx verify snapshot.json --stk --out comparison.json</code></details>';
   bind("m-verify",async()=>{
     const host=$("m-check-progress");
     $("m-verify").disabled=true;
     try{
       const data=await tracked(api,"mission/verify",{id:result.id,...eventSettings()},host);
       if(host.isConnected){result=data;await render(6)}
     }finally{if($("m-verify"))$("m-verify").disabled=false}
   });
   bind("m-snapshot",async()=>{
     const response=await fetch("/api/mission/snapshot",{method:"POST",headers:{"Content-Type":"application/json","X-Theatryx":"studio"},body:JSON.stringify({id:result.id})});
     if(!response.ok)throw Error("Snapshot download failed");
     download("snapshot.json",await response.blob(),"application/json");
   });
   bind("m-save-check",()=>download("verification.json",JSON.stringify(v,null,2),"application/json"));
   bind("m-import-check",()=>$("m-check-file").click());
   $("m-check-file").onchange=async ev=>{
      const file=ev.target.files[0];if(!file)return;
      try{result=await call("attach",{report:JSON.parse(await file.text())});await render(6)}catch(err){message(err.message)}
   };
   if(!v)return;
   const data=v.convergence.filter(r=>r.design===c.name);
   body.insertAdjacentHTML("beforeend",'<p>'+e(result.origin==="imported"?"Imported evidence. Confirm its source.":"Checked on this machine.")+' '+e(v.recommendation||"No recommendation")+'</p>'+
     v.issues.map(x=>'<p class="m-alert">'+e(x)+'</p>').join("")+
     '<h3>Convergence · '+e(c.name)+'</h3>'+table(["Sample s","Search s","Tolerance s","Windows","Delivered MB","Min Wh","Peak MB","Status","Rank"],data.map(r=>[r.sample_step_s,r.search_step_s,r.tolerance_s,r.windows,r.delivered_mb,r.minimum_wh,r.peak_mb,r.status,r.rank].map(fmt)))+
     table(["Search s","Requirement","Margin","Unit","Verdict"],data.flatMap(r=>r.checks.map(q=>[fmt(r.search_step_s),e(q.name),signed(q.margin),e(q.unit),e(q.status)])))+
     '<h3>Reference agreement</h3>'+v.scope.map(x=>'<p>'+e(x)+'</p>').join("")+
     (v.references.length?table(["Quantity","Count","Max","RMS","P95","Worst s","Limit","Result"],v.references.map(r=>[e(r.quantity),fmt(r.count),fmt(r.maximum),fmt(r.rms),fmt(r.p95),fmt(r.worst_s),fmt(r.tolerance),r.pass?"Pass":"Discrepancy"])):"<p>No STK comparison attached. Convergence checks only.</p>")+
     '<div id="m-residual"></div><details><summary>Evidence identity</summary><code>'+e(v.fingerprint)+'</code></details>');
   const requirements=data[0]?.checks||[];
   if(requirements.length){
     body.insertAdjacentHTML("beforeend",'<h3>Requirement margin by refinement</h3>'+list("m-limit-plot",requirements.map(q=>q.name),requirements[0].name)+'<p>Original, half step, quarter step</p><div id="m-limit-chart"></div>');
     const draw=()=>{
       const i=$("m-limit-plot").selectedIndex;
       plot($("m-limit-chart"),[{i:index,name:c.name,rows:data.map(row=>({margin:row.checks[i]?.margin}))}],"margin",requirements[i].unit||"",0);
     };
     $("m-limit-plot").onchange=draw;draw();
   }
   const choices=v.references.filter(x=>x.residuals.length);
   if(choices.length){
     const host=$("m-residual");
     host.innerHTML=list("m-series",choices.map(x=>x.quantity),choices[0].quantity)+'<div class="m-plot" id="m-reference-plot"></div>';
     const replot=()=>{const x=choices[$("m-series").selectedIndex],span=study.designs[c.name];
       const start=Date.parse((span.analyses[study.analysis].interval||span.interval).start);
       plot($("m-reference-plot"),[{i:index,name:x.quantity,rows:x.residuals.map(([t,residual])=>({time:new Date(start+t*1000).toISOString(),residual}))}],"residual","",x.tolerance)};
     $("m-series").onchange=replot;replot();
   }
 }
 async function render(next=tab){
   const ticket=++generation;
   study=structuredClone(result.study);
   tab=next;const c=result.cases[index];
   show("Mission Results",(result.id?list("m-export-type",formats,"zip")+b("m-export","Export study"):b("m-run","Run study",true))+b("m-config","Edit study"));
   flow.stage(({4:"Compare",5:"Report",6:"Verify"})[tab]||"Results",study.name+" · "+c.name+" · "+(result.verification?.status||(result.id?"provisional":"example preview")));
   $("m-tabs").innerHTML=tabs.map((t,i)=>'<button id="mt'+i+'" aria-pressed="'+(tab===i)+'">'+t+'</button>').join("")+
     '<label>Design '+list("m-design",result.cases.map(x=>x.name),c.name)+'</label>';
   $("m-design").onchange=()=>{index=$("m-design").selectedIndex;render().catch(err=>message(err.message))};
   tabs.forEach((_,i)=>bind("mt"+i,()=>render(i)));
   bind("m-config",()=>{study=structuredClone(result.study);return configure()});
   bind("m-run",run);
   bind("m-export",()=>sendFile({id:result.id,case:index,format:$("m-export-type").value},download));
   $("m-export-type")?.setAttribute("aria-label","Study export format");
   if($("m-export"))$("m-export").title="Export coverage for the selected design. ZIP includes the full study. Choose a specific dataset in Data Explorer.";
   if(!result.id&&[3,5].includes(tab))body.innerHTML="<p>Run the study to create a local snapshot with complete data and exports.</p>";
   else if(tab===0)body.innerHTML=summary(c);
   else if(tab===1)body.innerHTML='<h2>'+e(c.name)+' · '+badge(c.status)+'</h2>'+checks(c)+'<p>Positive margin indicates headroom. Limits are inclusive. Advisory checks do not determine feasibility. Decisions use unrounded values.</p>';
   else if(tab===2||tab===3){
     await dashboard(c,tab===3,ticket);
     if(tab===3&&ticket===generation){
       const profiles=Object.entries(study.designs[c.name].engineering?.platforms||{});
       const limits=profiles.flatMap(([k,v])=>[...(v.power?[[e(k),"Battery reserve",fmt(v.power.reserve_wh)+" Wh"]]:[]),...(v.storage?[[e(k),"Storage capacity",fmt(v.storage.capacity_mb)+" MB"]]:[])]);
       if(limits.length)body.insertAdjacentHTML("afterbegin",table(["Platform","Resource threshold","Limit"],limits));
     }
   }
   else if(tab===4){
     body.innerHTML='<h2>'+e(conclusion(c))+'</h2><p>Mandatory checks must pass. Goals are applied from left to right. Equal values tie.</p>'+table(["Rank","Design","Status",...study.objectives.map(m=>m.name+" · "+m.direction),"Blocking limits",""],result.cases.map((d,i)=>[result.ranking.findIndex(g=>g.includes(d.name))+1||"—",e(d.name),badge(d.status),...d.objectives.map(m=>fmt(m.actual)+" "+e(m.unit)),d.checks.filter(m=>m.mandatory&&m.status!=="PASS").map(m=>e(m.name)).join(", "),b("choose"+i,"Inspect")]))+compare()+
      '<h3>Campaign distributions</h3>'+ (Object.keys(c.campaign).length?table(["Metric","Min","P05","Median","P95","Max"],Object.entries(c.campaign).map(([key,r])=>[e(key),...["min","p05","p50","p95","max"].map(k=>fmt(r[k]))]))+"Failed variants · "+c.failures:"No campaign in this study.");
     if(result.id&&c.trials?.length){
        body.insertAdjacentHTML("beforeend",'<h3>Replay a saved variant</h3><div class="m-row"><select aria-label="Campaign variant" id="m-trial">'+c.trials.map(t=>'<option value="'+t.index+'">Variant '+t.index+' · '+e(t.error||("Delivered "+fmt(t.metrics.delivered_mb)+" MB · "+fmt(t.metrics.coverage_s)+" s coverage"))+'</option>').join("")+'</select>'+b("m-replay","Rerun in Full")+'</div>');
        bind("m-replay",async()=>{study=await call("replay",{variant:+$("m-trial").value});detail="full";await run()});
     }
     result.cases.forEach((_,i)=>bind("choose"+i,()=>{index=i;return render(0)}));
   }else if(tab===6)verification(c);
   else await explore({result,index,q:query,call,bind,download,reopen:evidence,saved:library.filter(x=>x.query).sort((a,b)=>Number(b.favorite)-Number(a.favorite)),saveQuery:async item=>{await save(item);await evidence(item.query);message("Query saved.")},
    draw:(node,rows,key,unit)=>plot(node,[{i:index,name:c.name,rows}],key,unit),
    add:(q,kind,bound,name)=>{
       study=structuredClone(result.study);
       const measure={query:q,name,field:q.field};
       if(kind==="require")study.requirements.push({...measure,...bound,mandatory:true});else study.objectives.push({...measure,direction:"max"});
       return configure().then(work.save);
    }});
   if(ticket!==generation)return;
   if(parent){
     $("m-actions").insertAdjacentHTML("afterbegin",b("parent-trade","Return to trial "+parent.index));
     bind("parent-trade",()=>parent.back());
     body.insertAdjacentHTML("afterbegin","<p>"+e(parent.name+" · "+parent.design+" · trial "+parent.index+" · "+c.detail+" replay")+"</p>");
   }
   if(result.warnings?.length)body.insertAdjacentHTML("afterbegin",'<p class="m-alert">'+e(result.warnings.join(" "))+'</p>');
   body.insertAdjacentHTML("afterbegin",'<div class="m-caption">'+e(study.name)+' · '+(c.detail==="summary"?"Summary · Rerun in Full for sample and state tables · ":"")+(study.example_id?"Illustrative thresholds · ":"")+(result.id?"Snapshot":"Bundled preview · Run study to save and explore results")+' · '+e(result.created)+'</div>'+c.warnings.map(w=>'<p class="m-alert">'+e(w)+'</p>').join(""));
   const capturedResult=result;
   async function tryChange(id,proposal=null){
     const next=structuredClone(capturedResult.study),name=c.name;
     if(Object.keys(next.designs).length>=10)throw Error("Edit a copy and remove a design before adding another. Ten designs are supported.");
     let label=name.slice(0,125)+" experiment",i=2;
     while(Object.hasOwn(next.designs,label))label=name.slice(0,125)+" experiment "+i++;
     next.designs[label]=proposal?.scenario||structuredClone(next.designs[name]);
     if(proposal)proposals.set(next,{...proposal.experiment,design:label});
     experiments.set(next,reference(capturedResult).name);
     study=next;
     await configure();
     $("study-architecture").revealInput(label,id||study.analysis);
     flow.stage("Design",label);
     work.save();
     const edit={selection:"edit",geometry:"edit",capabilities:"engineering",library:"library",editor:"editor"}[proposal?.option.editor];
     if(edit)$("arch-"+edit)?.click();
   }
   if(result.id&&[0,4,5].includes(tab)){
     body.insertAdjacentHTML("afterbegin",overview(result,c));
     bind("m-why",async()=>{await render(1);const f=body.querySelector(".diagnostic");if(f){f.open=true;f.scrollIntoView({block:"center"})}});
     const annotate=async review=>{
       const saved=await call("review",{review});
       if(result!==capturedResult||ticket!==generation)return;
       result.review=saved;await render();
     };
     bind("m-pin",()=>annotate({...result.review,baseline:c.name}));
     bind("m-try",()=>tryChange());
     bind("m-record",()=>annotate({...result.review,baseline:reference(result).name,candidate:c.name,reason:$("m-rationale").value.trim()}));
     if(c.checks.length){
       body.querySelector(".decision").insertAdjacentHTML("beforeend",b("m-explore","Diagnostics · Explore solutions"));
       bind("m-explore",async()=>{await render(1);$("diag-open")?.click()});
     }
     const experiment=result.review?.experiment;
     if(experiment){
       body.querySelector(".decision").insertAdjacentHTML("beforeend",'<div class="eng-links">Experiment · '+e(experiment.action+" · "+experiment.design+" · "+experiment.outcome)+' '+b("m-keep","Retain experiment")+b("m-reject","Reject experiment")+'</div>');
       const mark=outcome=>annotate({...result.review,experiment:{...experiment,outcome}});
       bind("m-keep",()=>mark("retained"));bind("m-reject",()=>mark("rejected"));
     }
     loadImpact(result,c,call).catch(err=>{if(ticket===generation)message(err.message)});
   }
   if(tab===0||tab===1||tab===4){
     const entry=document.createElement("details");
     entry.className="arch-inspect";
     entry.innerHTML='<summary>Inspect architecture · Platforms and sensors · '+e(c.name)+' · '+Object.keys(study.designs[c.name].sensors).length+' sensors</summary><div></div>';
     body.prepend(entry);
     entry.insertAdjacentHTML("afterend",inventory(study.designs[c.name],study.analysis));
     const captured=result;
     entry.ontoggle=()=>{
       if(entry.open&&entry.isConnected&&!entry.lastChild.children.length)
         architecture(entry.lastChild,{api,study:captured.study,evaluated:captured.cases,design:c.name,detail:c.detail,
           copy:async name=>{study=structuredClone(captured.study);await configure();$("study-architecture").querySelectorAll("[data-design]")[Object.keys(study.designs).indexOf(name)].click();$("design-set").scrollIntoView()}});
     };
   }
   if(tab===1){
     const entry=body.querySelector(".arch-inspect");
     const info=investigations(result,c);
     if(result.id&&c.checks.length){
       body.insertAdjacentHTML("beforeend",'<div class="m-row">'+b("diag-open","Visual diagnostics · Explore solutions")+'</div><section id="diag-panel"></section>');
       function showDiagnostics(i){
         const host=$("diag-panel");
         diagnostics(host,capturedResult,c,call,proposal=>tryChange(proposal.option.focus,proposal),point,()=>render(6),()=>render(3),message,i);
         host.scrollIntoView({block:"start"});
       }
       bind("diag-open",()=>showDiagnostics(Math.max(0,c.checks.findIndex(x=>x.status!=="PASS"))));
       c.checks.forEach((check,i)=>{
         $("m-evidence"+i)?.insertAdjacentHTML("afterend",b("diag-"+i,"Diagnose"));
         bind("diag-"+i,()=>showDiagnostics(i));
       });
     }
     if(info)body.insertAdjacentHTML("beforeend",'<h3>Investigate requirements</h3>'+info);
     c.checks.forEach((check,i)=>{
       const focus=c.diagnostics?.[i]?.focus||study.analysis;
       bind("m-change"+i,()=>tryChange(focus));
       bind("m-focus"+i,()=>{
         entry.open=true;
         architecture(entry.lastChild,{api,study:result.study,detail:c.detail,design:c.name,evaluated:result.cases,
           copy:()=>tryChange(focus)}).reveal(focus);
         entry.scrollIntoView({block:"start"});
       });
       if(check.status==="PASS")return;
       const target=$("m-evidence"+i);
       if(!target)return;
       target.insertAdjacentHTML("afterend",b("m-inputs"+i,"Inspect inputs"));
       bind("m-inputs"+i,()=>{
         entry.open=true;
         entry.scrollIntoView({block:"start"});
         const doc=result.study.designs[c.name],where=study.requirements[i].query.where||{};
         const id=[...where.sensor||[],...where.platform||[],...where.target||[]].find(key=>Object.hasOwn(doc.sensors,key)||Object.hasOwn(doc.satellites,key)||Object.hasOwn(doc.facilities,key));
         architecture(entry.lastChild,{api,study:result.study,detail:c.detail,design:c.name,evaluated:result.cases,
           copy:()=>{study=structuredClone(result.study);return configure()}}).reveal(id||study.analysis);
       });
     });
   }
   if(result.id&&tab===0){
     body.querySelector(".m-verdict")?.insertAdjacentHTML("beforeend",'<div class="m-row">'+b("m-review","Verification · "+(result.verification?.status||"Provisional"))+'<span>'+e(result.verification?.status==="verified"?"Stable on tested grids. Review the resolution and scope.":result.verification?"Decision withheld. Inspect the changed evidence.":"Review two finer grids before choosing a design.")+'</span></div>');
     bind("m-review",()=>render(6));
   }
   c.checks.forEach((_,i)=>bind("m-evidence"+i,()=>evidence(study.requirements[i].query)));
   bind("m-performance",()=>render(2));bind("m-trades",()=>render(4));bind("m-data",()=>render(5));
 }
 return {stage:flow.stage,example,current,history,results:()=>result?render():history(),home:flow.home,
    reset:(doc,keep)=>{if(!keep){study=result=parent=null;inTrade=false}flow.stage("Design",doc.name)}};

}
