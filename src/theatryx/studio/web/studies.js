import { $, esc, modal, menu } from "./forms.js";

export async function browse(api, open, mission) {
  const list = await api("examples");
  const filter = key => '<label class="field">'+(key==="kind"?"Study type":"Platform")+
    '<select name="'+key+'"><option value="">All</option>'+
    [...new Set(list.map(x => x[key]))].map(x=>'<option>'+esc(x)+'</option>').join("")+'</select></label>';
  modal("Browse examples", '<label class="field">Find an engineering question<input name="query" type="search" placeholder="e.g. coverage, imaging, pass"></label>'+
    '<div class="fleet-grid">'+filter("kind")+filter("platform")+'</div><p class="info">Synthetic, offline studies. Each opens as an editable copy.</p>'+
    '<button type="button" id="study-trades">Advanced trade studies</button><details><summary>Engineering fidelity · model 4 studies</summary><button class="chooser" id="study-image" type="button">Image to analyst deadline<small>Compare cameras and ground stations, then check processing time</small></button><label class="field">Regional mission sizing<select id="study-regional"><option value="base">15 Wh / 100 MB</option><option value="storage">15 Wh / 150 MB</option><option value="power">20 Wh / 100 MB</option><option value="both">20 Wh / 150 MB</option></select></label><button type="button" id="study-day">Review 480-pair study</button></details><div id="matches"></div>',null,null,form=>{
    $("study-trades").onclick=()=>mission("","trade");
    $("study-image").onclick=()=>mission("image","setup");
    $("study-day").onclick=()=>mission("regional-"+$("study-regional").value,"setup");
    function refresh(){
      const f=new FormData(form);
      const rows=list.filter(x=>["kind","platform"].every(k=>!f.get(k)||f.get(k)===x[k]) &&
        Object.values(x).join(" ").toLowerCase().includes(f.get("query").toLowerCase().trim()));
      $("matches").innerHTML=rows.map(x=>'<button type="button" class="chooser">'+esc(x.title)+
        '<small>'+esc(x.kind+" · "+x.platform+" · "+x.question)+'</small></button>').join("") || "No matching studies.";
      $("matches").querySelectorAll("button").forEach((b,i)=>b.onclick=async()=>{
        b.disabled=true;
        try{
          const x=rows[i], study=await api("examples",{id:x.id});
          if (!b.isConnected || !$("dialog").open) return;
          const p=study.plan, d=study.base;
          const fleet=Object.values({...d.facilities,...d.satellites});
          const sensors=Object.values(d.sensors);
          const inventory='<p><b>Starting scenario</b> · '+fleet.length+' platforms · '+sensors.length+' sensors</p>'+
            '<p>'+fleet.slice(0,5).map(o=>esc(o.name)).join(", ")+(fleet.length>5?" …":"")+'</p>'+
            '<p>'+sensors.slice(0,5).map(o=>esc(o.name)).join(", ")+(sensors.length>5?" …":"")+'</p>';
          modal(x.title,'<p>'+esc(x.question)+'</p><p>'+esc(x.change)+'</p>'+inventory+'<p class="info">Revision '+esc(x.revision)+
            ' · '+p.duration_s/60+' min · '+p.pairs.length+' pairs · ~'+p.estimated.toLocaleString()+
            ' evaluations · '+esc(p.detail)+' detail</p><p>UTC · WGS 84 · Synthetic design inputs. Inspect the properties before running.</p>',
            "Open editable copy",()=>open({...study,...x}),()=>{
              $("fields").insertAdjacentHTML("beforeend",'<div class="m-row"><button type="button" id="design-study">Inspect architecture</button><button type="button" id="preview-study">Preview results</button><button type="button" class="primary" id="run-study">Run study</button><button type="button" id="setup-study">Review requirements</button></div><p>Run study evaluates the configured designs. Open an editable copy to follow the guide manually.</p>');
              for(const mode of ["run","preview","setup","design"])$(mode+"-study").onclick=()=>mission(x.id,mode);
            });
        }catch(e){$("form-error").textContent=e.message;b.disabled=false;}
      });
    }
    form.oninput=refresh;
    refresh();
  });
}

function differences(before,after,path=[]){
  if(JSON.stringify(before)===JSON.stringify(after)) return [];
  if(before && after && typeof before==="object" && !Array.isArray(before))
    return [...new Set([...Object.keys(before),...Object.keys(after)])].flatMap(k=>differences(before[k],after[k],[...path,k]));
  return [{path,before,after}];
}

export function guide(study, doc, apply) {
  const changes=differences(study.base,study.variant);
  const conflict=changes.some(c=>JSON.stringify(c.path.reduce((o,k)=>o?.[k],doc))!==JSON.stringify(c.before));
  modal(study.title,'<p>'+esc(study.question)+'</p><ol><li>Run the baseline and pin it in Results.</li><li>'+
    esc(study.change)+'</li><li>Run again, open Compare and export the evidence.</li></ol>'+
    '<h3>Proposed edits</h3>'+changes.map(c=>'<p><code>'+esc(c.path.join("."))+'</code><br>'+esc(JSON.stringify(c.before))+
      ' → '+esc(JSON.stringify(c.after))+'</p>').join("")+
    '<details><summary>Expected behavior</summary><p>'+esc(study.expected)+'</p></details>'+
    (conflict?'<p>The proposed fields already changed. Undo the change or open another copy to start over.</p>':''),
    "Apply variation",conflict?null:async()=>{
      const d=structuredClone(doc);
      for(const {path,after} of changes) {
        const parent=path.slice(0,-1).reduce((o,k)=>o[k],d);
        if(after===undefined)delete parent[path.at(-1)];
        else parent[path.at(-1)]=structuredClone(after);
      }
      await apply(d,study.analysis);
    });
}

export function presets(seed,doc,save){
  const sat=seed.satellites.surveyor, site=seed.facilities.coast;
  const items=[
    ["LEO imager","600 km · 52° inclination",sat,seed.sensors.camera],
    ["Near-polar orbiter","600 km · 98° inclination",{...sat,orbit:{...sat.orbit,inclination_deg:98}},null],
    ["Tracking station","5° mask · 85° steering",site,seed.sensors.telescope],
    ["Fixed ground instrument","5° mask · zenith cone",site,{...seed.sensors.telescope,mount:{...seed.sensors.telescope.mount,mode:"fixed",steering_limit_deg:0}}],
    ["Point target","WGS 84 · 0° mask",{...site,role:"Target",minimum_elevation_deg:0},null],
  ];
  menu("Synthetic platform presets",items.map(([name,help,obj,sensor])=>[name,help,()=>{
    const d=structuredClone(doc),id="preset_"+crypto.randomUUID().replaceAll("-","").slice(0,12);
    const value=structuredClone(obj);
    value.name=name;
    if(value.orbit)value.orbit.epoch=d.interval.start;
    d[value.orbit?"satellites":"facilities"][id]=value;
    if(sensor)d.sensors[id+"_sensor"]={...sensor,platform:id};
    modal(name,'<p>Review the initial values. Edit the platform and its sensor separately in Properties.</p><pre>'+esc(JSON.stringify({platform:value,sensor:d.sensors[id+"_sensor"]},null,2))+'</pre>',"Add platform",()=>save(d,id));
  }]));
}
