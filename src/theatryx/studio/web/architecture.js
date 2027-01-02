import {fleet} from "./fleet.js";
import {equipment} from "./equipment.js";
import {$, esc, modal, menu, facilityForm, satelliteForm, sensorForm, analysisForm} from "./forms.js";
import {properties as engineering, dependencies} from "./engineering.js";
import {platformType, sensorType, fields, title, value, differences} from "./explorer.js";
import {createMap} from "./map.js";

const sessions = new WeakMap();
const keys = Object.keys;
const groups = ["satellites","facilities","sensors","analyses"];
const kind = (doc,id) => groups.find(g=>Object.hasOwn(doc[g],id));
const object = (doc,id) => doc[kind(doc,id)]?.[id];
const profile = (doc,id) => doc.engineering?.[doc.sensors[id]?"sensors":"platforms"]?.[id];
const button = (id,text,extra="") => '<button type="button" id="arch-'+id+'" '+extra+'>'+esc(text)+'</button>';
const titles = {satellites:"Spacecraft",facilities:"Sites and vehicles",sensors:"Sensors",analyses:"Analyses"};
function selected(doc,analysis) {
  const active=doc.analyses[analysis];
  const ids=new Set([analysis,...active.sensors,...active.targets]);
  for(const id of active.sensors)ids.add(doc.sensors[id]?.platform);
  return ids;
}
function references(study) {
  const refs=[];
  for(const m of [...study.requirements,...study.objectives]){
    const where=m.query.where||{};
    for(const key of ["sensor","platform","target"]){
      for(const id of where[key]||[])refs.push({id,measure:m.name});
    }
  }
  return refs;
}
export function scopeSummary(study,doc){
  const a=doc.analyses[study.analysis];
  const active=selected(doc,study.analysis);
  const warnings=references(study).filter(({id})=>!active.has(id)).map(({id,measure})=>
    measure+" · "+id+(kind(doc,id)?" outside analysis":" missing from design"));
  return '<p>'+a.sensors.length+' of '+keys(doc.sensors).length+' sensors selected · '+a.targets.length+' targets</p>'+
    (warnings.length?'<p class="m-alert">'+warnings.map(esc).join("<br>")+'</p>':"");
}
function opticsSummary(optics){
  if(!optics)return "";
  const angle=n=>(360/Math.PI*Math.atan(n*optics.pixel_um/2000/optics.focal_mm)).toPrecision(5)+"°";
  return "<p>Detector field of view · "+angle(optics.width_px)+" × "+angle(optics.height_px)+" (full width × height, derived from detector and focal length)</p>";
}
function controlled(trade,study) {
  return [
    ...(trade?.axes||[]).flatMap(a=>a.paths.map(path=>({path,rule:a.name+" · "+a.values.join(", ")+" "+a.unit}))),
    ...(trade?.uncertainty||study.sweep?.variables||[]).map(u=>({path:u.path,rule:"Draw · "+JSON.stringify(u)}))
  ];
}
function baseValue(doc,study,path) {
  if(path.startsWith("model.")){
    const [,mid,key]=path.split(".");
    return study.models.find(m=>m.identity.id===mid)?.parameters[key];
  }
  if(path.endsWith(".platform_count")){
    const sensors=doc.analyses[path.split(".")[1]]?.sensors||[];
    return new Set(sensors.map(k=>doc.sensors[k].platform)).size;
  }
  return path.split(".").reduce((obj,key)=>obj?.[key],doc);
}

// Reuse one study map. Never overwrite the open editor's camera or document.
let atlas;
function mapPanel(api) {
  if(atlas)return atlas;
  const node=document.createElement("div");
  node.className="arch-map";
  node.innerHTML='<div class="arch-tools"><button data-map="view2" aria-pressed="true">2D map</button><button data-map="view3" aria-pressed="false">3D globe</button><button data-map="zoom-in" aria-label="Zoom in">+</button><button data-map="zoom-out" aria-label="Zoom out">−</button><button data-map="fit">Fit</button></div>'+
    '<div data-map="map-area"><canvas data-map="map2" aria-label="Study map"></canvas><div data-map="map3" hidden></div><button data-map="place" hidden>Cancel</button><button data-map="retry-tiles" hidden>Retry imagery</button><small>Natural Earth</small></div>'+
    '<span data-map="map-status" role="status"></span><label>Scenario time · <output></output><input type="range" min="0" max="1000" value="0"></label><small>Geometry preview only. Run the analysis for contact windows.</small>';
  const map=createMap(id=>id==="editor"?node:node.querySelector('[data-map="'+id+'"]'));
  atlas={node,map};
  map.initMap(id=>atlas.pick(id),api);
  return atlas;
}

function instructions(study,doc,trade,trial) {
  const controls=controlled(trade,study);
  const source=trial?trade.base.designs[trial.architecture]:doc;
  let html='<p>Model '+esc(doc.model_version)+' · '+esc(doc.interval.start)+' – '+esc(doc.interval.end)+' · UTC</p>';
  if(controls.length){
    html+='<h4>Controlled inputs</h4>'+controls.map(({path,rule})=>'<p><b>'+esc(path)+'</b><br>Base '+esc(value(baseValue(source,trade?.base||study,path)))+' · '+esc(rule)+
      (trial?' · Trial input '+esc(value(trial.inputs[path]))+' · Resolved '+esc(value(baseValue(doc,study,path))):'')+'</p>').join("");
  }
  for(const model of study.models||[])html+='<h4>Processing · '+esc(model.identity.id)+'</h4>'+fields(model);
  if(doc.engineering?.requests)html+='<details><summary>Observation requests · '+keys(doc.engineering.requests).length+'</summary>'+fields(doc.engineering.requests)+'</details>';
  if(doc.earth_orientation)html+='<details><summary>Earth orientation</summary>'+fields(doc.earth_orientation)+'</details>';
  if(keys(doc.sources||{}).length)html+='<details><summary>Input sources</summary>'+fields(doc.sources)+'</details>';
  return html;
}

export function inventory(doc,analysis){
  const a=doc.analyses[analysis];
  if(!a)return "";
  const platforms={...doc.satellites,...doc.facilities};
  const row=(group,format)=>keys(group).slice(0,5).map(id=>esc(format(id))).join(" · ")+(keys(group).length>5?" …":"");
  const roles=id=>["power","storage","route","available"].filter(k=>{
    const v=profile(doc,id)?.[k];return Array.isArray(v)?v.length:!!v;
  }).join(", ");
  return '<div class="inventory"><div><b>Platforms · '+keys(platforms).length+'</b>'+row(platforms,id=>platforms[id].name+(roles(id)?" ("+roles(id)+")":""))+'</div>'+
    '<div><b>Sensors · '+a.sensors.length+' of '+keys(doc.sensors).length+' selected</b>'+row(doc.sensors,id=>doc.sensors[id].name+" ("+sensorType(doc,id)+(a.sensors.includes(id)?"":", inactive")+")")+'</div>'+
    '<div><b>Targets · '+a.targets.length+'</b>'+a.targets.slice(0,5).map(id=>esc(platforms[id]?.name||id)).join(" · ")+(a.targets.length>5?" …":"")+'</div></div>';
}

function stateFor(study) {
  if(!sessions.has(study))sessions.set(study,{past:[],future:[],phase:0});
  return sessions.get(study);
}
export function architecture(host,options) {
  const {api,study,trade,trial,save,full,copy,detail="summary",sync=()=>{}}=options;
  const state=stateFor(study);
  if(!state.name&&options.view){
    state.name=options.view.name;
    state.id=options.view.id;
    state.phase=options.view.phase||0;
  }
  host.architectureView=()=>({name:state.name,id:state.id,phase:state.phase,reference:options.reference,experiment:options.experiment});
  host.showObject=(name,id)=>{state.name=name;state.id=id;rerender()};
  const designs=keys(study.designs);
  const name=options.design||state.name;
  state.name=designs.includes(name)?name:designs[0];
  const doc=study.designs[state.name], analysis=study.analysis;
  const otherNames=designs.filter(n=>n!==state.name);
  const active=selected(doc,analysis);
  const selectedInputs=doc.analyses[analysis];
  if(!state.id||!kind(doc,state.id))state.id=keys(doc.satellites)[0]||keys(doc.facilities)[0]||analysis;
  const find=key=>host.querySelector("#arch-"+key);
  const report=error=>{find("status").textContent=error.message||String(error)};
  const safe=fn=>async ev=>{try{await fn(ev)}catch(err){report(err)}};
  const bind=(key,fn)=>{const el=find(key);if(el)el.onclick=safe(fn)};
  const rerender=()=>architecture(host,{...options,design:null});
  const pills=designs.map((key,i)=>'<button data-design="'+i+'" aria-pressed="'+(key===state.name)+'">'+esc(key)+'</button>').join("");
  const choices=otherNames.map((n,i)=>'<option value="'+i+'">'+esc(n)+'</option>').join("");
  const tools=save?button("add","+ Platform")+button("library","Equipment library")+button("clone","Duplicate design")+button("undo","Undo",state.past.length?"":"disabled")+button("redo","Redo",state.future.length?"":"disabled")+button("editor","Open full editor"):copy?button("copy",trial?"Create design from trial":"Edit a copy"):"";
  host.className="architecture";
  host.innerHTML=(trade&&save?inventory(doc,analysis):'')+'<div class="arch-top"><div class="arch-tools">'+button("toggle","Explorer",'aria-controls="arch-explorer" aria-expanded="true"')+pills+'</div><div class="arch-tools">'+tools+'</div></div>'+
    '<div class="arch-count"><strong>'+esc(state.name)+'</strong> · '+(keys(doc.satellites).length+keys(doc.facilities).length)+' platforms · '+selectedInputs.sensors.length+' of '+keys(doc.sensors).length+' sensors selected · '+selectedInputs.targets.length+(selectedInputs.targets.length===1?' target · ':' targets · ')+esc(analysis)+
    ' · '+esc(trial?"Trial "+trial.index+" · read only":save?"Working copy · rerun after editing":"Read only")+'</div>'+
    '<div id="arch-status" role="alert"></div><div class="arch-layout">'+
    '<aside id="arch-explorer"><h4>Platforms and sensors</h4><input id="arch-query" type="search" placeholder="Find an object" aria-label="Find an object"><label class="m-inline"><input type="checkbox" id="arch-active"> Active only</label><div id="arch-tree"></div></aside>'+
    '<section class="arch-center"><div id="arch-map"></div><div id="arch-ready" role="status"></div><details id="arch-assumptions"><summary>Assumptions and inputs'+(controlled(trade,study).length?" · controlled variables":"")+'</summary></details></section>'+
    '<aside id="arch-props" aria-label="Object properties"></aside></div>'+
    (choices?'<details id="arch-compare"><summary>Compare designs</summary><div class="arch-tools"><label>Compare '+esc(state.name)+' with <select id="arch-other">'+choices+'</select></label><label class="m-inline"><input type="checkbox" id="arch-only" checked> Show differences only</label></div><div id="arch-diff"></div></details>':'');
  host.querySelectorAll("[data-design]").forEach(el=>el.onclick=()=>{state.name=designs[+el.dataset.design];rerender()});
  function showExplorer(show){
    state.collapsed=!show;
    find("explorer").hidden=!show;
    find("toggle").setAttribute("aria-expanded",String(show));
    host.classList.toggle("arch-compact",!show);
    window.dispatchEvent(new Event("resize"));
  }
  bind("toggle",()=>showExplorer(state.collapsed));
  if(state.collapsed)showExplorer(false);
  const assumptions=find("assumptions");
  assumptions.ontoggle=()=>{
    if(assumptions.open&&!assumptions.querySelector("p"))assumptions.insertAdjacentHTML("beforeend",instructions(study,doc,trade,trial));
  };
  if(trial)assumptions.open=true;
  const children=new Map();
  for(const [id,s] of Object.entries(doc.sensors)){
    if(!children.has(s.platform))children.set(s.platform,[]);
    children.get(s.platform).push(id);
  }
  const atlasView=mapPanel(api);
  const {node,map}=atlasView;
  const owner=find("map");
  owner.append(node);
  const live=()=>host.isConnected&&node.parentElement===owner;
  const slider=node.querySelector("input");
  slider.value=state.phase;
  let paths={};
  function draw(){
    if(!live())return;
    const phase=state.phase/1000;
    const sensor=doc.sensors[state.id];
    const target=sensor?.target||(sensor&&selectedInputs.targets.length===1?selectedInputs.targets[0]:null);
    map.update(doc,paths,state.id,phase,target);
    const start=Date.parse(doc.interval.start);
    node.querySelector("output").textContent=new Date(start+phase*(Date.parse(doc.interval.end)-start)).toISOString();
  }
  slider.oninput=()=>{state.phase=+slider.value;draw()};
  draw();
  const scene=async()=>{
    const status=node.querySelector('[data-map="map-status"]');
    status.textContent="Calculating paths…";
    try{
      const data=await api("scene",{scenario:doc});
      if(!live())return;
      paths=data;status.textContent="";draw();
    }catch(err){if(live())status.textContent="Paths unavailable · "+err.message}
  };
  atlasView.observer?.disconnect();
  const observer=atlasView.observer=new IntersectionObserver(entries=>{
    if(!live()||entries.some(x=>x.isIntersecting)){
      observer.disconnect();
      if(live())scene();
    }
  });
  observer.observe(owner);
  function pick(id,focus=false){
    if(!kind(doc,id))return;
    state.id=id;
    for(const el of host.querySelectorAll("[data-object]")){
      const chosen=el.dataset.object===id;
      el.setAttribute("aria-pressed",String(chosen));
      if(chosen&&focus){
        el.closest("details").open=true;
        el.scrollIntoView({block:"nearest"});
      }
    }
    inspect();
    draw();
  }
  function reveal(id){
    if(state.collapsed)showExplorer(true);
    layout.reset();
    pageSize=Infinity;
    find("query").value="";
    find("active").checked=false;
    tree();
    pick(id,true);
  }
  host.revealInput=(name,id)=>{
    state.name=name;
    state.id=id;
    const panel=rerender();
    panel.reveal(state.id);
    host.scrollIntoView({block:"start"});
    host.querySelector('[data-object][aria-pressed="true"]')?.focus({preventScroll:true});
  };
  atlasView.pick=reveal;
  const layout=fleet({doc,study,name:state.name,analysis,api,save,find,active,tree,replace,options});
  let pageSize=80;
  function tree(){
    const query=find("query").value.toLowerCase().trim();
    const only=find("active").checked;
    const matches=layout.matches;
    function row(id){
      const item=object(doc,id);
      const type=doc.sensors[id]?sensorType(doc,id):doc.analyses[id]?"Analysis":platformType(doc,id);
      return '<div class="fleet-row">'+layout.row(id)+'<button data-object="'+esc(id)+'" aria-pressed="'+(state.id===id)+'"><b>'+esc(item.name)+'</b><small>'+esc(type)+(active.has(id)?"":" · inactive")+'</small></button></div>';
    }
    const buckets=new Map();
    let total=0;
    for(const group of ["satellites","facilities","analyses"]){
      for(const id of keys(doc[group])){
        const sensors=(children.get(id)||[]).filter(k=>matches(k)||(query&&matches(id)&&(!only||active.has(k))&&find("mode").value==="all"));
        if(!matches(id)&&!sensors.length)continue;
        if(++total>pageSize&&id!==state.id&&!sensors.includes(state.id)&&group!=="analyses")continue;
        const bucket=group==="analyses"?titles[group]:layout.group(id);
        if(!buckets.has(bucket))buckets.set(bucket,[]);
        buckets.get(bucket).push(row(id)+(sensors.length?'<div class="arch-children">'+sensors.map(row).join("")+'</div>':""));
      }
    }
    find("tree").innerHTML=[...buckets].map(([key,rows])=>'<details open><summary>'+esc(key)+' · '+rows.length+'</summary>'+rows.join("")+'</details>').join("")||'<p>No matching objects.</p>';
    if(total>pageSize){
      find("tree").insertAdjacentHTML("beforeend",button("more","Show more · "+total+" matches"));
      bind("more",()=>{pageSize+=80;tree()});
    }
    layout.bind();
    const rows=Array.from(find("tree").querySelectorAll("[data-object]"));
    for(const el of rows)el.onclick=()=>pick(el.dataset.object);
    if(!rows.length){
      find("props").innerHTML="<p>Clear the search or change the active filter to inspect an object.</p>";
      map.update(doc,paths,null,state.phase/1000,null);
    }else if(!rows.some(el=>el.dataset.object===state.id))pick(rows[0].dataset.object);
    else inspect();
  }
  find("query").oninput=tree;
  find("active").onchange=tree;
  let paired=null;
  const recorded=options.evaluated?.find(c=>c.name===state.name)?.evaluated;
  function scope(id){
    if(id===analysis)return "Analysis";
    if(!active.has(id))return "Installed · inactive";
    const matches=p=>p.includes(id)||doc.sensors[p[0]]?.platform===id;
    const eligible=paired?.some(matches);
    const tested=recorded?.some(p=>matches([p.sensor,p.target]));
    return ["Selected",paired?(eligible?"compatible":"no compatible pair"):"",recorded?(tested?"evaluated":"no evaluation recorded"):""].filter(Boolean).join(" · ");
  }
  function inspect(){
    const id=state.id, item=object(doc,id), type=kind(doc,id);
    const sensor=type==="sensors", task=type==="analyses", platform=!task&&!sensor;
    const settings=profile(doc,id);
    const source=doc.sources?.[id];
    const controlledFields=controlled(trade,study).filter(c=>c.path.split(".").includes(id));
    const role=task?"Analysis":sensor?sensorType(doc,id):platformType(doc,id);
    const actions=save?'<div class="arch-tools">'+button("edit","Edit "+(task?"analysis":sensor?"sensor":"platform"))+
      (task?"":button("engineering","Capabilities and limits")+button("publish","Save to library"))+
      (platform?button("attach","+ Sensor"):"")+
      (task?"":button("duplicate","Duplicate")+button("remove","Remove"))+'</div>':"";
    const absent=task?[]:sensor?["optics","radio"]:["power","storage"];
    const missing=absent.filter(key=>settings?.[key]==null).map(title);
    const requests=Object.entries(doc.engineering?.requests||{}).filter(([,r])=>[r.sensor,r.transfer_via,r.target,r.receiver].includes(id));
    const relationships=task?"":requests.length?'<p>Planner · '+esc(requests.map(([key])=>key).join(", "))+'</p>':"";
    find("props").innerHTML='<small>'+esc(role)+' · '+'<span id="arch-scope">'+scope(id)+'</span>' +'</small>'+
      '<h4>'+esc(item.name)+'</h4><code>'+esc(id)+'</code>'+actions+
      (task?"":button("role",save?"Edit analysis selection":"View analysis"))+
      '<p>'+esc(source?.file||"Scenario definition")+'</p>'+(source?.kind==="Equipment"?fields(source.fields):"")+relationships+
      (controlledFields.length?'<p class="arch-hint">Controlled by '+esc(controlledFields.map(c=>c.rule).join(" · "))+'</p>':"")+
      (task?"":dependencies(doc,id,study,trade))+
      fields(item)+
      (settings?'<h4>Engineering settings</h4>'+fields(settings):task?"":'<p>No engineering profile configured.</p>')+
      (missing.length?'<small>Not configured · '+esc(missing.join(", "))+'</small>':"")+
      opticsSummary(settings?.optics)+'<details><summary>Advanced data</summary><pre>'+esc(JSON.stringify({item,settings,source},null,2))+'</pre></details>';
    find("props").scrollTop=0;
    bind("role",()=>{reveal(analysis);if(save)edit("analyses",analysis)});
    bind("edit",()=>edit(type,id));
    bind("publish",()=>equipment(api,{doc,id,publish:true}));
    bind("engineering",()=>engineering(doc,id,next=>replace(next,id),study,trade,controlledFields));
    bind("attach",()=>edit("sensors",null,id));
    bind("duplicate",()=>duplicate(id));
    bind("remove",()=>remove(id));
  }
  tree();

  async function readiness(){
    const panel=find("ready");
    const check='<button type="button" id="arch-check">Inspect analysis</button>';
    panel.textContent="Checking configuration…";
    try{
      const result=await api("preflight",{scenario:doc,analysis,detail});
      if(!panel.isConnected)return;
      paired=result.pairs;
      if(find("scope"))find("scope").textContent=scope(state.id);
      const included=new Set(result.pairs.flat());
      const unused=[...doc.analyses[analysis].sensors,...doc.analyses[analysis].targets].filter(k=>!included.has(k));
      panel.innerHTML='<b>'+result.pairs.length+' compatible pairs</b> · '+result.excluded+' excluded'+
        (unused.length?'<p>Without a compatible pair · '+esc(unused.join(", "))+'</p>':"")+
        (recorded?'<p>'+recorded.length+' evaluated pairs in the saved result</p>':'')+
        '<p>'+esc(detail)+' · '+result.estimated.toLocaleString()+' estimated evaluations</p>'+check;
    }catch(err){
      if(!panel.isConnected)return;
      panel.innerHTML='<p class="m-alert">'+esc(err.message)+'</p>'+check;
    }
    bind("check",()=>reveal(analysis));
  }
  readiness();

  function compare(){
    const peer=otherNames[+find("other").value];
    const left=study.designs[state.name],right=study.designs[peer];
    const rows=differences(left,right);
    const first=selected(left,analysis),second=selected(right,analysis);
    for(const id of new Set([...first,...second])){
      if(first.has(id)===second.has(id)||!object(left,id)||!object(right,id))continue;
      rows.unshift({path:[kind(right,id),id,"analysis_selection"],before:first.has(id)?"Enabled":"Inactive",after:second.has(id)?"Enabled":"Inactive"});
    }
    const stats=groups.map(g=>[titles[g],keys(left[g]).length,keys(right[g]).length]);
    const changed=rows.map(({path,before,after},i)=>{
      const label=before===undefined?"Added":after===undefined?"Removed":"Changed";
      const open=path.some(key=>kind(left,key)||kind(right,key));
      const field=path.slice(0,-1).concat(title(path.at(-1))).join(" / ");
      const short=v=>typeof v==="object"&&v!==null?'<details><summary>'+esc(v.name||"View values")+'</summary><pre>'+esc(JSON.stringify(v,null,2))+'</pre></details>':esc(value(v));
      return '<tr><td>'+label+'<br>'+(open?'<button data-change="'+i+'">'+esc(field)+'</button>':esc(field))+'</td><td>'+short(before)+'</td><td>'+short(after)+'</td></tr>';
    });
    const totals=stats.filter(([,a,b])=>!find("only").checked||a!==b).map(([k,a,b])=>'<tr><td>'+k+'</td><td>'+a+'</td><td>'+b+'</td></tr>');
    if(!find("only").checked){
      for(const g of groups)for(const id of keys(left[g])){
        if(right[g][id]&&!rows.some(row=>row.path.includes(id)))totals.push('<tr><td>Unchanged · '+esc(id)+'</td><td>'+esc(left[g][id].name)+'</td><td>'+esc(right[g][id].name)+'</td></tr>');
      }
    }
    find("diff").innerHTML='<p>'+rows.length+' changed inputs · '+(rows.length?"Select a changed object to inspect it.":"Identical scenario inputs. Expect no change from configuration.")+'</p><div class="m-table"><table><thead><tr><th>Input</th><th>'+esc(state.name)+'</th><th>'+esc(peer)+'</th></tr></thead><tbody>'+totals.concat(changed).join("")+'</tbody></table></div>';
    for(const el of find("diff").querySelectorAll("[data-change]"))el.onclick=()=>{
      const {path,after}=rows[+el.dataset.change];
      const id=path.find(key=>kind(right,key)||kind(left,key));
      state.name=after!==undefined&&kind(right,id)?peer:state.name;
      state.id=id;
      rerender();
      const props=find("props");
      const field=Array.from(props.querySelectorAll("[data-field]")).find(item=>item.dataset.field===path.at(-1));
      if(field)field.classList.add("arch-highlight");
      const target=field||props.querySelector("h4");
      target.tabIndex=-1;
      target.focus({preventScroll:true});
      target.scrollIntoView({block:"nearest"});
    };
  }
  if(choices){
    find("other").onchange=find("only").onchange=compare;
    find("compare").ontoggle=()=>{if(find("compare")?.open)compare()};
  }

  // Validate the complete working copy before replacing any live design.
  async function commit(next,name,id,move="edit"){
    if(keys(next).length===0)throw Error("Keep at least one design.");
    if(move!=="return")sync();
    const pin=options.reference;
    if(pin&&differences(study.designs[pin],next[pin]).length)throw Error("The pinned baseline is protected. Release the pin or edit its copy.");
    if(move==="return"&&!next[name]?.analyses[analysis])throw Error("Restore the study analysis "+analysis+" before returning.");
    if(options.experiment&&(!next[options.experiment.design]||!next[options.experiment.source]))throw Error("Keep the source and experiment designs or release the pin first.");
    if(move==="return"){
      for(const {id,measure} of references(study)){
        if(kind(study.designs[name],id)&&!kind(next[name],id))throw Error("Restore "+id+" or remove the reference in "+measure+" first.");
      }
    }
    const checked=await api("mission/validate",{study:{...study,designs:next}});
    if(trade)await api("mission/trade/validate",{study:{...trade,base:checked}});
    if(move!=="return"&&!host.isConnected)throw Error("The study changed. Reopen the design.");
    const old={designs:study.designs,name:state.name,id:state.id};
    if(move==="undo"){state.future.push(old);state.past.pop()}
    else {
      state.past.push(old);
      if(state.past.length>20)state.past.shift();
      if(move==="redo")state.future.pop();else state.future=[];
    }
    state.name=name;state.id=id;
    study.designs=checked.designs;
    return save(study);
  }
  function replace(next,id,move){
    if(move!=="return"&&!next.engineering && next.scenario_version==="1")next.scenario_version="2";
    return commit({...study.designs,[state.name]:next},state.name,id,move);
  }
  function unique(d,prefix){
    let i=1;
    while(kind(d,prefix+i)||Object.hasOwn(d.sources||{},prefix+i))i++;
    return prefix+i;
  }
  function edit(group,id,parent){
    const old=doc[group][id];
    const key=id||unique(doc,{satellites:"sat",facilities:"site",sensors:"sensor"}[group]);
    const apply=val=>{
      const next=structuredClone(doc);
      next[group][key]={...old,...val};
      return replace(next,key);
    };
    if(group==="satellites"){
      if(old && (!old.orbit||old.orbit.record||old.orbit.line1||old.orbit.rows||old.constellation))throw Error("Use Open full editor for imported or constellation orbits.");
      return satelliteForm(old,doc.interval,apply);
    }
    if(group==="facilities")return facilityForm(old,apply,null);
    if(group==="analyses")return analysisForm(old,doc,apply);
    const pid=old?.platform||parent;
    const targets=doc.engineering?{...doc.facilities,...doc.satellites}:doc.facilities[pid]?doc.satellites:doc.facilities;
    return sensorForm(old,pid,!!doc.facilities[pid],apply,Object.fromEntries(Object.entries(targets).filter(([k])=>k!==pid)));
  }
  function duplicate(id){
    const d=structuredClone(doc),group=kind(doc,id);
    const clone=(g,from,parent)=>{
      const key=unique(d,g==="sensors"?"sensor":g==="satellites"?"sat":"site");
      const item=d[g][key]=structuredClone(d[g][from]);
      if(parent)item.platform=parent;
      item.name+=" copy";
      const profiles=g==="sensors"?d.engineering?.sensors:d.engineering?.platforms;
      if(profiles?.[from])profiles[key]=structuredClone(profiles[from]);
      return key;
    };
    const key=clone(group,id);
    for(const child of children.get(id)||[])clone("sensors",child,key);
    return replace(d,key);
  }
  function remove(id){
    const group=kind(doc,id);
    if(children.get(id)?.length)throw Error("Remove attached sensors first.");
    for(const a of Object.values(doc.analyses))if(a.sensors.includes(id)||a.targets.includes(id))throw Error("Deselect this object in "+a.name+" first.");
    if(Object.values(doc.sensors).some(s=>s.target===id))throw Error("Change the tracking target first.");
    if(doc.sources?.[id]&&doc.sources[id].kind!=="Equipment")throw Error("Manage imported source objects in the full editor.");
    const used=references(study).find(ref=>ref.id===id);
    if(used)throw Error("Remove the reference in "+used.measure+" first.");
    if(Object.values(doc.engineering?.requests||{}).some(r=>[r.sensor,r.transfer_via,r.target,r.receiver].includes(id)))throw Error("Update the observation request in the full editor first.");
    if(controlled(trade,study).some(c=>c.path.split(".").includes(id)))throw Error("This object is a controlled input.");
    modal("Remove "+object(doc,id).name+"?","<p>Remove this object from the working design?</p>","Remove",()=>{
      const d=structuredClone(doc);
      delete d[group][id];
      if(d.sources?.[id]?.kind==="Equipment")delete d.sources[id];
      if(d.engineering)delete d.engineering[group==="sensors"?"sensors":"platforms"]?.[id];
      return replace(d,analysis);
    });
  }
  bind("library",()=>equipment(api,{doc,id:state.id,analysis,apply:(next,id)=>replace(next,id)}));
  bind("add",()=>menu("Add platform",[
    ["Ground facility","Station, place or target",()=>edit("facilities")],
    ["Satellite","Design orbit",()=>edit("satellites")],
    ["Open full editor","Vehicles, constellations, or catalog sources",()=>find("editor").click()]
  ]));
  bind("clone",()=>modal("Duplicate design",'<label class="field">Design name<input name="design" maxlength="150" required value="'+esc(state.name+" copy")+'"></label>',"Duplicate",form=>{
    const label=form.get("design").trim();
    if(!label||label in study.designs)throw Error("Enter a unique design name.");
    return commit({...study.designs,[label]:structuredClone(doc)},label,state.id);
  }));
  for(const [action,stack] of [["undo",state.past],["redo",state.future]])bind(action,()=>{
    const v=stack.at(-1);
    return commit(v.designs,v.name,v.id,action);
  });
  bind("editor",()=>{sync();return full(state.name,(edited,id)=>replace(edited,id,"return"),state.id)});
  bind("copy",()=>copy(state.name));
  return {commit,reveal};
}
