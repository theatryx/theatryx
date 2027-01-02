import {$,esc,modal} from "./forms.js";
import {platformType,sensorType,differences,value} from "./explorer.js";
import {table} from "./explore.js";

const fields={minimum_elevation_deg:"Minimum elevation (°)",half_angle_deg:"Half angle (°)",steering_limit_deg:"Steering limit (°)",active_w:"Active load (W)",dwell_s:"Minimum dwell (s)",data_mbps:"Data generated (Mbit/s)",selected:"Analysis participation",profile:"Capability profile"};
const select=(id,title,items)=>'<label class="field">'+esc(title)+'<select id="'+id+'">'+items.map(([k,v])=>'<option value="'+esc(k)+'">'+esc(v)+'</option>').join("")+'</select></label>';
export function fleet({doc,study,name,analysis,api,save,find,active,tree,replace,options}){
  const ids=new Set(),all={...doc.satellites,...doc.facilities,...doc.sensors};
  const key="theatryx.layout.1."+JSON.stringify([study.name,name,Object.keys(all).sort()]);
  let prefs={groups:{},filters:[]},updates=null;
  try{prefs=JSON.parse(localStorage.getItem(key))||prefs}catch{}
  const savePrefs=()=>{try{localStorage.setItem(key,JSON.stringify(prefs))}catch{find("status").textContent="Browser storage unavailable. Views last for this session only."}};
  const modes=[["all","All objects"],["inactive","Inactive"],["missing","No capability profile"],["failed","Failed requirement scope"],["updates","New revision available"],["equipment","From equipment library"]];
  const failed=new Set();
  const evaluated=options.evaluated?.find(c=>c.name===name);
  for(const c of evaluated?.checks||[])if(c.status!=="PASS"){
    const scope=c.scope?.requested||{};
    for(const id of [...scope.sensor||[],...scope.platform||[],...scope.target||[]])failed.add(id);
    if(!scope.sensor?.length&&!scope.platform?.length)for(const id of active)failed.add(id);
  }
  const profile=k=>doc.engineering?.[doc.sensors[k]?"sensors":"platforms"]?.[k];
  const group=k=>prefs.groups[k]||doc.satellites[k]?.constellation||platformType(doc,k);
  function matches(k){
    const mode=find("mode").value,q=find("query").value.toLowerCase().trim();
    const v=all[k]||doc.analyses[k],s=doc.sources?.[k],p=profile(k);
    const type=doc.sensors[k]?sensorType(doc,k):group(k);
    return (!find("active").checked||active.has(k))&&
      [v.name,k,type,prefs.groups[k],s?.file,s?.fields?.source,s?.fields?.library,...Object.keys(p||{}).filter(j=>p[j]!=null)].join(" ").toLowerCase().includes(q)&&
      (mode==="all"||mode==="inactive"&&!active.has(k)||mode==="missing"&&all[k]&&!p||mode==="failed"&&failed.has(k)||mode==="updates"&&updates?.has(k)||mode==="equipment"&&s?.kind==="Equipment");
  }
  find("tree").insertAdjacentHTML("beforebegin",'<details id="arch-organize"><summary>Filters and groups</summary>'+select("arch-mode","Show",modes)+
    '<div id="arch-filters"></div><button type="button" id="arch-saveview">Save filter</button></details>'+
    (save?'<button type="button" id="arch-multi">Select multiple</button><div id="arch-batch" hidden><button id="arch-selectall">Select matches</button><button id="arch-bulk">Edit</button><button id="arch-group">Group</button></div>':""));
  const reset=()=>{find("mode").value="all";find("query").value="";find("active").checked=false};
  const apply=async()=>{
    if(find("mode").value==="updates"){
      try{
        const data=await api("mission/equipment/list",{});
        if(!find("mode"))return;
        updates=new Set(Object.entries(doc.sources||{}).filter(([,s])=>data.items.some(r=>!r.archived&&r.id===s.fields?.component&&r.target===s.fields.library&&r.revision>+s.fields.revision)).map(([k])=>k));
        find("status").textContent=data.warnings.join(" ");
      }catch(err){find("status").textContent=err.message;return}
    }
    tree();
  };
  find("mode").onchange=apply;
  function filters(){
    find("filters").innerHTML=prefs.filters.map((item,i)=>'<button data-view="'+i+'">'+esc(item.name)+'</button>').join("");
    find("filters").querySelectorAll("button").forEach(btn=>btn.onclick=()=>{
      const f=prefs.filters[+btn.dataset.view];
      find("query").value=f.q;find("mode").value=f.mode;find("active").checked=f.active;apply();
    });
  }
  filters();
  find("saveview").onclick=()=>modal("Save local filter",'<label class="field">Name<input name="label" required maxlength="80"></label>',"Save",f=>{
    const name=f.get("label").trim();
    if(!name)throw Error("Enter a filter name.");
    prefs.filters=[...prefs.filters.filter(v=>v.name!==name),{name,mode:find("mode").value,active:find("active").checked,q:find("query").value}];
    savePrefs();filters();
  });
  const multi=()=>save&&!find("batch").hidden;
  const row=k=>multi()&&all[k]?'<input type="checkbox" aria-label="Select '+esc(k)+'" data-pick-object="'+esc(k)+'" '+(ids.has(k)?"checked":"")+'>':"";
  const count=()=>{if(save){find("bulk").textContent="Edit "+ids.size;find("bulk").disabled=find("group").disabled=!ids.size}};
  function bind(){
    find("tree").querySelectorAll("[data-pick-object]").forEach(el=>el.onchange=()=>{ids[el.checked?"add":"delete"](el.dataset.pickObject);count()});
    count();
  }
  if(save){
    find("multi").onclick=()=>{find("batch").hidden=multi();find("multi").textContent=multi()?"End selection":"Select multiple";ids.clear();tree()};
    find("selectall").onclick=()=>{Object.keys(all).filter(matches).forEach(id=>ids.add(id));tree()};
    find("group").onclick=()=>modal("Local display group",'<label class="field">Group name · blank restores defaults<input name="group" maxlength="80"></label>',"Apply",f=>{
      for(const k of ids)prefs.groups[k]=f.get("group").trim();
      savePrefs();tree();
    });
    find("bulk").onclick=()=>edit([...ids]);
  }
  function edit(chosen){
    const sensors=chosen.every(k=>doc.sensors[k]),sites=chosen.every(k=>doc.facilities[k]),space=chosen.every(k=>doc.satellites[k]);
    const choices=Object.entries(fields).filter(([key])=>key==="profile"?doc.engineering&&(sites||sensors||space):key==="minimum_elevation_deg"?sites:sensors&&(doc.engineering||["half_angle_deg","steering_limit_deg","selected"].includes(key)));
    if(!choices.length){find("status").textContent="Select only compatible sites, sensors or engineering platforms together.";return}
    let profiles=[];
    modal("Bulk edit",'<p>'+chosen.length+' selected · all changes apply together</p>'+select("fleet-field","Property",choices)+'<div id="fleet-input"></div><div id="fleet-current"></div>',"Preview changes",async()=>{
      const field=$("fleet-field").value,control=$("fleet-value");
      if(!control||control.value==="")throw Error("Choose a value.");
      const profile=field==="profile"?profiles[Number(control.value)]:null;
      const next=await api("mission/bulk",{scenario:doc,analysis,ids:chosen,field,value:field==="selected"?control.value==="yes":Number(control.value),profile:profile&&{target:profile.target,id:profile.id,revision:profile.revision}});
      const diff=differences(doc,next);
      if(!diff.length)throw Error("No values changed.");
      modal("Review changes",'<p>'+esc(chosen.join(", "))+'</p>'+table(["Input","Before","After"],diff.map(d=>[esc(d.path.join(" / ")),esc(value(d.before)),esc(value(d.after))])),"Apply together",()=>replace(next,chosen[0]));
    },()=>{
      const update=async()=>{
        const field=$("fleet-field").value;
        const current=chosen.map(k=>[esc(k),esc(value(field==="selected"?doc.analyses[analysis].sensors.includes(k):field==="profile"?profile(k):all[k][field]??all[k].mount?.[field]??profile(k)?.[field]))]);
        $("fleet-current").innerHTML=(new Set(current.map(v=>v[1])).size>1?"<p>Mixed values</p>":"")+table(["Object","Current value"],current);
        const node=$("fleet-input");
        node.innerHTML=field==="selected"?select("fleet-value","Selection",[["yes","Include"],["no","Exclude"]]):'<label class="field">New value<input id="fleet-value" type="number" required step="any"></label>';
        if(field==="profile"){
          node.textContent="Loading profiles…";
          try{
            const data=await api("mission/equipment/list",{});
            if(!node.isConnected||$("fleet-field").value!=="profile")return;
            profiles=data.items.filter(v=>!v.archived&&v.kind==="capability"&&v.group===(sites?"facilities":space?"satellites":"sensors"));
            node.innerHTML=profiles.length?select("fleet-value","Profile",profiles.map((p,i)=>[i,p.name+" · "+p.target+" · r"+p.revision])):"No compatible saved profiles.";
          }catch(err){node.textContent=err.message}
        }
      };
      $("fleet-field").onchange=update;update();
    });
  }
  return {matches,group,row,bind,reset};
}
