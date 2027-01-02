import {facilityForm, satelliteForm, sensorForm} from "./forms.js";
import {properties, routeEditor, upgrade} from "./engineering.js";

const action=(key,label)=>'<button type="button" id="eq-'+key+'">'+esc(label)+'</button>';
const categories=[["all","All equipment"],["spacecraft","Space"],["aircraft","Air"],["vessel","Maritime"],["vehicle","Ground vehicle"],["fixed","Ground site"],["sensor","Sensors"],["radio","Communications"],["capability","Capabilities"],["assembly","Assemblies"]];

async function author(api,item,template){
  // Temporary mounts let standalone instruments use the same validated forms as a design.
  const sample=Object.values((await api("mission/definition",{id:template||"network"})).designs)[0];
  const p=item?.payload,profileOnly=p?.kind==="capability";
  let d={...structuredClone(sample),name:"Equipment workbench",scenario_version:"2",model_version:"2",satellites:{},facilities:{},sensors:{},analyses:{},sources:{}};
  delete d.engineering;
  let root=p?.root||"platform",focus=root;
  const stage=(next,key)=>{d=next;focus=key;show()};
  const attach=(key,platform,old)=>sensorForm(old,platform,!!d.facilities[platform],v=>{
    d.sensors[key]=v;stage(d,key);
  },Object.fromEntries(Object.entries({...d.satellites,...d.facilities}).filter(([id])=>id!==platform)));
  function edit(key,group){
    const old=d[group][key];
    const done=v=>{d[group][key]=v;stage(d,key)};
    if(group==="sensors")return attach(key,old.platform,old);
    if(group==="satellites")return satelliteForm(old,d.interval,done);
    const kind=d.engineering?.platforms[key]?.kind;
    if(["vehicle","aircraft","vessel"].includes(kind))return routeEditor(d,key,api,stage,null,kind);
    facilityForm(old,done,null);
  }
  function show(){
    const group=d.sensors[focus]?"sensors":d.satellites[focus]?"satellites":"facilities";
    const obj=d[group][focus],profile=d.engineering?.[group==="sensors"?"sensors":"platforms"]?.[focus];
    const keys=Object.keys(d.sensors).filter(k=>d.sensors[k].platform===root);
    const editable=!profileOnly&&(group!=="satellites"||obj.orbit?.semimajor_axis_km!=null);
    const nav=[root,...keys];
    modal("Equipment workbench",'<p>Working copy · Select an item to edit. Review the values before saving a revision.</p><div class="eq-tools">'+
      nav.map((k,i)=>action("member"+i,(focus===k?"✓ ":"")+(d.sensors[k]||d.satellites[k]||d.facilities[k]).name)).join("")+
      '</div><div class="eq-tools">'+(editable?action("geometry","Edit geometry"):"")+action("settings","Capabilities and limits")+
      (!profileOnly&&!d.sensors[root]?action("attach","Attach sensor"):"")+'</div>'+readable({definition:profileOnly?"Capability only · assign a destination when inserting":obj,capabilities:profile??"Not configured"}),
      "Review and save",async()=>{
        const id=focus===root?root:focus;
        const kind=profileOnly?"capability":d.sensors[id]?"sensor":"assembly";
        await api("mission/equipment/validate",{scenario:d,object:id,kind});
        return equipment(api,{doc:d,id,publish:true,from:item});
      },()=>{
        nav.forEach((k,i)=>$("eq-member"+i).onclick=()=>stage(d,k));
        if(editable)$("eq-geometry").onclick=()=>edit(focus,group);
        $("eq-settings").onclick=()=>properties(d,focus,stage);
        if($("eq-attach"))$("eq-attach").onclick=()=>{
          let i=1;while(d.sensors["sensor"+i]||d.facilities["sensor"+i]||d.satellites["sensor"+i])i++;
          attach("sensor"+i,root,null);
        };
        if(focus!==root)$("submit").textContent="Save selected sensor";
        if(focus===root&&keys.length)$("submit").textContent="Review and save assembly";
      });
  }
  if(template){
    d=structuredClone(sample);
    d.analyses={};
    if(d.engineering)d.engineering.requests={};
    const ids=[...Object.keys(d.satellites),...Object.keys(d.facilities),...Object.keys(d.sensors)];
    return modal("Synthetic templates",choose("template","Starting equipment",ids.map(k=>[k,(d.satellites[k]||d.facilities[k]||d.sensors[k]).name])),"Use a copy",f=>{root=f.get("template");stage(d,root)});
  }
  if(p){
    if(p.profile||Object.keys(p.instruments).length)d=upgrade(d);
    if(p.model_version==="4")d.model_version=d.scenario_version="4";
    const site=Object.values(sample.facilities)[0],sat=Object.values(sample.satellites)[0];
    if(p.group!=="sensors")d[p.group][root]=p.platform||(p.group==="facilities"?site:sat);
    else if(!p.sensors[root]){
      d.sensors[root]={...sample.sensors.telescope,platform:"mount"};
    }
    Object.assign(d.sensors,p.sensors);
    for(const sensor of Object.values(d.sensors)){
      if(p.group==="sensors")d.facilities[sensor.platform]=site;
      if(sensor.target)d.satellites[sensor.target]=sat;
    }
    if(p.profile)d.engineering.platforms[root]=p.profile;
    if(p.profile?.route?.length)d.interval={start:p.profile.route[0].time,end:p.profile.route.at(-1).time};
    if(d.engineering)Object.assign(d.engineering.sensors,p.instruments);
    return show();
  }
  modal("New equipment",choose("category","Create equipment",categories.slice(1,8))+
    '<p>For a profile, configure capabilities and save capabilities only. Select a platform to build an assembly. Standalone sensors are assigned to a real platform at insertion.</p>'+
    field("start","Reference start UTC",d.interval.start)+field("end","Reference end UTC",d.interval.end),
    "Create working copy",f=>{
      const kind=f.get("category");
      d.interval={start:f.get("start"),end:f.get("end")};
      if(kind==="sensor"||kind==="radio"){
        root="instrument";d.facilities.mount=Object.values(sample.facilities)[0];
        return attach(root,"mount",null);
      }
      if(["aircraft","vehicle","vessel"].includes(kind))return routeEditor(d,root,api,stage,null,kind);
      edit(root,kind==="spacecraft"?"satellites":"facilities");
    });
}
import { $, esc, modal } from "./forms.js";

import {fields, title as label, value, differences} from "./explorer.js";

const field=(key,text,value="",required=true)=>'<label class="field">'+esc(text)+'<input name="'+key+'" value="'+esc(value)+'" '+(required?"required":"")+' maxlength="'+(key==="name"?150:300)+'"></label>';
const choose=(name,label,items,selected)=>'<label class="field">'+esc(label)+'<select name="'+name+'" required>'+items.map(([key,value])=>'<option value="'+esc(key)+'" '+(key===selected?"selected":"")+'>'+esc(value)+'</option>').join("")+'</select></label>';
const ref=row=>({target:row.target,id:row.id,revision:row.revision});
const readable=v=>'<div class="equipment-details">'+fields(v)+'</div>';
function revisionPreview(changes){
  const show=v=>v&&typeof v==="object"&&!Array.isArray(v)?readable(v):esc(value(v));
  return '<div class="equipment-details">'+changes.slice(0,60).map(({path,before,after})=>{
    const operation=before===undefined?"Add":after===undefined?"Remove":"Change";
    return '<section><strong>'+operation+' · '+esc(path.map(label).join(" / "))+'</strong>'+
      (before===undefined?"":'<p>Before</p>'+show(before))+
      (after===undefined?"":'<p>After</p>'+show(after))+'</section>';
  }).join("")+(changes.length>60?"<p>First 60 changes shown. Review the full data below.</p>":"")+'</div>';
}
const pretty=v=>'<pre class="equipment-data">'+esc(JSON.stringify(v,null,2))+'</pre>';
const objectList=(objects,skip)=>[["","Choose an object"],...Object.entries(objects).filter(([k])=>k!==skip).map(([k,v])=>[k,v.name+" · "+k])];
const title=row=>row.name+" · r"+row.revision+" · "+row.target+(row.cached?" (offline)":"");

export async function equipment(api,{doc,id,analysis,apply,publish=false,from}={}){
  const call=(path,body={})=>api("mission/equipment/"+path,body);
  const sensor=doc?.sensors[id],platform=doc?.satellites[id]||doc?.facilities[id];
  const group=sensor?"sensors":doc?.satellites[id]?"satellites":"facilities";
  let catalog;
  const report=err=>{$("form-error").textContent=err.message||String(err)};
  const safe=fn=>async()=>{try{await fn()}catch(err){report(err)}};
  async function refresh(){
    const pending=$("eq-loading");
    const current=await call("list");
    if(!pending?.isConnected||!$("dialog").open)return;
    catalog=current;
    if(publish)save();else browse();
  }
  function browse(){
    const warnings=catalog.warnings.map(w=>'<p class="info">'+esc(w)+'</p>').join("");
    modal("Equipment library",warnings+'<p>'+(!catalog.team?"Personal library · Start Studio with --team-library and an existing folder to share revisions.":"Shared revisions are copied into studies. Updates require review.")+'</p>'+
      '<div class="eq-tools">'+action("new","New equipment")+action("template","Synthetic templates")+'</div><div class="eq-tools">'+choose("collection","Collection",[["all","All collections"],["local","Personal"],["team","Team"],["archived","Archived"]])+choose("category","Category",categories)+
      '<label class="field">Find equipment<input id="eq-query" type="search" placeholder="Name, type, capability or source"></label></div>'+
      '<div class="m-row"><label><input type="checkbox" id="eq-history"> Show previous revisions</label> <button type="button" id="eq-import">Import local copy</button><input type="file" accept=".json" id="eq-file" hidden></div>'+
      '<div id="eq-list"></div>',null,null,form=>{
      $("eq-new").onclick=safe(()=>author(api));
      $("eq-template").onclick=()=>modal("Synthetic templates",choose("example","Equipment collection",[["network","Ground network"],["image","Imaging and downlink"]]),"Browse",f=>author(api,null,f.get("example")));
      form.elements.category.onchange=form.elements.collection.onchange=filter;
      function filter(){
        const q=$("eq-query").value.trim().toLowerCase();
        const category=form.elements.category.value,collection=form.elements.collection.value;
        const rows=catalog.items.filter((r,i,all)=>(collection==="archived"?r.archived:!r.archived&&(collection==="all"||r.target===collection))&&
          (category==="all"||[r.kind,r.category,...r.capabilities].includes(category))&&($("eq-history").checked||!all.some(x=>x.target===r.target&&x.id===r.id&&x.revision>r.revision))&&
          [r.name,r.kind,r.group,r.source,"r"+r.revision,r.description,r.applicability,r.change,...(r.capabilities||[])].join(" ").toLowerCase().includes(q));
        $("eq-list").innerHTML=rows.map((row,i)=>{
          const update=doc&&Object.values(doc.sources||{}).some(s=>s.fields?.component===row.id&&s.fields.library===row.target&&+s.fields.revision<row.revision);
          return '<button type="button" data-equipment="'+i+'" class="chooser">'+esc(title(row))+
            '<small>'+esc([row.kind,row.group,...row.capabilities||[],row.source].join(" · "))+'</small>'+
            (row.change?'<small>'+esc(row.change)+'</small>':"")+(update?'<small>Review available update</small>':"")+'</button>';
        }).join("")||"<p>No matching entries. Choose a platform or sensor in Design and select Save to library.</p>";
        $("eq-list").querySelectorAll("button").forEach(button=>button.onclick=safe(()=>inspect(rows[+button.dataset.equipment])));
      }
      $("eq-history").onchange=$("eq-query").oninput=filter;
      $("eq-import").onclick=()=>$("eq-file").click();
      $("eq-file").onchange=safe(async()=>{
        const f=$("eq-file").files[0];
        if(!f)return;
        if(f.size>4194304)throw Error("Choose an equipment file up to 4 MiB.");
        const item=JSON.parse(await f.text());
        save(item,true);
      });
      filter();
    });
  }

  function save(component=null,importing=false){
    const object=sensor||platform;
    const kinds=component?[[component.payload.kind,component.payload.kind]]:sensor?[["sensor","Sensor"]]:[["assembly","Platform and attached sensors"],["platform","Platform only"]];
    if(!component&&doc.engineering?.[sensor?"sensors":"platforms"]?.[id])kinds.push(["capability","Capabilities only"]);
    if(from?.payload.kind==="capability")kinds.splice(0,kinds.length,["capability","Capabilities only"]);
    const targets=[["local","Personal library"]];
    if(!importing&&catalog.team&&!catalog.offline)targets.push(["team","Team folder · publish immediately"]);
    const name=component?.name||from?.name||object.name;
    const html=(catalog.offline?'<p class="info">Team folder unavailable. Save locally and publish explicitly after reconnecting.</p>':"")+
      choose("kind","Include",kinds)+choose("target","Destination",targets)+
      '<div id="eq-versions"></div>'+
      field("name","Equipment name",name)+field("source","Source",component?.source||from?.source||"")+
      field("applicability","Applicability and limits",component?.applicability||from?.applicability||"")+
      field("description","Description",component?.description||from?.description||"",false)+field("change","Revision notes","",false)+
      '<p>Only selected equipment and its settings are saved. Review the values for suitability before sharing.</p>'+
      '<details><summary>Review equipment</summary>'+readable(component?.payload||(from?.payload.kind==="capability"?doc.engineering?.[sensor?"sensors":"platforms"]?.[id]:null)||{
        object,settings:doc.engineering?.[sensor?"sensors":"platforms"]?.[id],
        attached:platform?Object.entries(doc.sensors).filter(([,s])=>s.platform===id).map(([k,v])=>({sensor:v,capabilities:doc.engineering?.sensors[k]})):undefined
      })+'</details>';
    modal(importing?"Import equipment":"Save to library",html,"Save revision",async values=>{
      const args=Object.fromEntries(values),row=catalog.items[Number(args.previous)];
      if(row&&args.previous!=="new")Object.assign(args,ref(row));
      const saved=await call("publish",{...args,...(component?{component}:{scenario:doc,object:id})});
      modal("Equipment saved","<p>"+esc(saved.name)+" · revision "+saved.revision+" · "+esc(args.target)+"</p><p>Studies using earlier values remain unchanged.</p>","Done",()=>{});
    },form=>{
      const change=()=>{
        const values=new FormData(form),entries=catalog.items.flatMap((r,i)=>!importing&&r.target===values.get("target")&&r.kind===values.get("kind")&&r.group===(component?.payload.group||group)&&
          !catalog.items.some(a=>a.id===r.id&&a.target===r.target&&a.revision>r.revision)?[[String(i),"Update "+title(r)]]:[]);
        $("eq-versions").innerHTML=choose("previous","Revision",[["new","New item"],...entries]);
        const indicator=()=>{
          form.elements.change.required=form.elements.previous.value!=="new";
          $("submit").textContent=values.get("target")==="team"?"Publish to team":"Save locally";
        };
        form.elements.previous.onchange=indicator;indicator();
      };
      form.elements.kind.onchange=form.elements.target.onchange=change;change();
    });
  }
  async function inspect(row){
    const item=await call("get",ref(row));
    if(!$("eq-list")||!$("dialog").open)return;
    const p=item.payload;
    const roots=Object.entries(doc?.sources||{}).filter(([k,v])=>v.fields?.component===row.id&&v.fields.library===row.target&&v.fields.slot==="root"&&+v.fields.revision<row.revision&&doc[p.group]?.[k]);
    const all={...doc?.satellites,...doc?.facilities};
    let html='<p>'+esc(item.description)+'</p><p>'+esc(item.source+" · "+item.applicability)+'</p><p>Source model '+esc(p.model_version)+' · '+esc(item.updated)+'</p>'+
      '<div class="m-row"><button type="button" id="eq-back">All equipment</button> <button type="button" id="eq-export">Export JSON</button>'+
      (row.target==="local"&&catalog.team&&!catalog.offline?' <button type="button" id="eq-share">Publish a copy</button>':"")+'</div>';
    const versions=catalog.items.filter(v=>v.id===row.id&&v.target===row.target&&v.revision!==row.revision);
    html+='<div class="eq-tools">'+action("edit","Edit a copy")+action("copy","Duplicate")+action("usage","Local usage")+(row.target==="local"?action("archive",row.archived?"Restore":"Archive"):"")+'</div><div id="eq-used" role="status"></div>'+
      (versions.length?choose("compare","Compare this revision with",versions.map(v=>[String(v.revision),title(v)]))+action("diff","Compare revisions")+'<div id="eq-delta"></div>':"");
    if(doc){
      if(roots.length)html+=choose("replace","Review available update",[["","Insert independent copy"],...roots.map(([k])=>[k,"Update "+doc[p.group][k].name])]).replace(" required","");
      if(p.kind==="sensor"||p.kind==="capability"){
        const available=p.kind==="sensor"?all:doc[p.group];
        html+=choose("parent",p.kind==="sensor"?"Attach to":"Apply capabilities to",objectList(available),available[id]?id:sensor?.platform);
      }
      for(const [key,s] of Object.entries(p.sensors)){
        if(s.target)html+=choose("map-"+key,"Target for "+s.name+" (original "+s.target+")",objectList(all));
      }
      if(Object.keys(p.sensors).length&&analysis)html+='<label><input id="eq-select" name="activate" type="checkbox"> Select sensors in '+esc(analysis)+'</label>';
    }
    html+='<details open><summary>Resolved input values</summary>'+readable(p)+'</details>';
    modal(title(row),html,doc?"Preview changes":null,!doc?null:async f=>{
      const targets=Object.fromEntries(Object.keys(p.sensors).map(key=>[key,f.get("map-"+key)]));
      const result=await call("apply",{...ref(row),scenario:doc,targets,parent:f.get("parent"),replace:f.get("replace"),activate:f.has("activate"),analysis});
      const next=result.scenario;
      const changes=differences(doc,next);
      const active=analysis?next.analyses[analysis].sensors:null;
      const sensors=result.sensors.map(k=>esc(next.sensors[k].name)+(active?(active.includes(k)?" · selected":" · inactive"):""));
      const summary='<p>'+esc(title(row))+' · '+changes.length+' changes. The source revision remains intact.</p>'+
        '<p><strong>'+esc(next[p.group][result.object].name)+'</strong> · '+esc(result.object)+'</p>'+
        (sensors.length?'<p>'+sensors.join("<br>")+'</p>':"");
      modal("Review equipment changes",summary+revisionPreview(changes)+'<details><summary>Full change data</summary>'+pretty(changes)+'</details>',"Apply to design",()=>apply(next,result.object));
    },form=>{
      $("eq-back").onclick=browse;
      $("eq-edit").onclick=safe(()=>author(api,item));
      $("eq-copy").onclick=()=>save({...item,name:item.name+" copy"},true);
      $("eq-usage").onclick=safe(async()=>{
        const host=$("eq-used"),rows=(await call("usage",ref(row))).usage;
        host.innerHTML=rows.map(v=>'<p>'+esc(v.name+" · "+v.kind+" · r"+v.revisions.join(", "))+'</p>').join("")||"<p>No known local snapshots or scenarios use this item.</p>";
      });
      if($("eq-archive"))$("eq-archive").onclick=safe(async()=>{
        await call("archive",{...ref(row),archived:!row.archived});
        catalog=await call("list");browse();
      });
      if($("eq-diff"))$("eq-diff").onclick=safe(async()=>{
        const host=$("eq-delta"),other=await call("get",{...ref(row),revision:Number(form.elements.compare.value)});
        host.innerHTML=revisionPreview(differences(other,item));
      });
      if($("eq-share"))$("eq-share").onclick=()=>save(item);
      $("eq-export").onclick=()=>{
        const link=document.createElement("a");
        link.href=URL.createObjectURL(new Blob([JSON.stringify(item)],{type:"application/json"}));
        link.download="equipment-"+item.id+"-"+item.revision+".json";link.click();
        setTimeout(()=>URL.revokeObjectURL(link.href),1000);
      };
      if(roots.length&&form.elements.parent){
        form.elements.replace.onchange=()=>{form.elements.parent.disabled=!!form.elements.replace.value};
      }
    });
  }
  modal("Equipment library",'<p id="eq-loading" role="status">Reading equipment…</p>');
  try{await refresh()}catch(err){report(err)}
}
