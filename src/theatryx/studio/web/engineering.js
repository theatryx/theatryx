import { $, esc, modal } from "./forms.js";

export function upgrade(doc){
  const d=structuredClone(doc);
  d.model_version=d.scenario_version=doc.model_version==="4"?"4":"3";
  d.engineering ??= {};
  for(const k of ["platforms","sensors","requests"]) d.engineering[k] ??= {};
  return d;
}
const section=(title,fields,open=false)=>'<details '+(open?"open":"")+'><summary>'+esc(title)+'</summary><div class="fleet-grid">'+fields+'</div></details>';
const input=(name,label,value="",type="number",required=false)=>'<label class="field">'+esc(label)+'<input name="'+esc(name)+'" type="'+type+'" value="'+esc(value)+'" step="any" '+(required?"required":"")+'></label>';
const select=(name,label,items,value)=>'<label class="field">'+esc(label)+'<select name="'+name+'">'+items.map(([k,v])=>'<option value="'+esc(k)+'" '+(k===value?'selected':'')+'>'+esc(v)+'</option>').join("")+'</select></label>';
const fieldGroup=(data,fields,prefix="")=>Object.entries(fields).map(([k,label])=>input(prefix+k,label,data?.[k]??"")).join("");
const fields=(f,keys,prefix="")=>Object.fromEntries(Object.keys(keys).filter(k=>f.get(prefix+k)!==""&&f.get(prefix+k)!=null).map(k=>[k,Number(f.get(prefix+k))]));
const table=(name,label,rows,keys=null)=>'<label class="field span">'+esc(label)+'<textarea name="'+name+'" rows="3" placeholder="One row per line, comma separated">'+esc((rows||[]).map(r=>(keys?keys.map(k=>r[k]):r).join(", ")).join("\n"))+'</textarea></label>';
function readTable(f,name,keys=null) {
  return String(f.get(name)||"").split(/\r?\n/).filter(s=>s.trim()).map((row,i)=>{
    const vals=row.split(",").map(v=>v.trim());
    if(keys&&keys.length!==vals.length || vals.some(x=>!x))throw Error(name+" · Check row "+(i+1));
    const n=vals.map((v,j)=>{
      if(["time","start","end"].includes(keys?.[j])) return v;
      if(!Number.isFinite(Number(v)))throw Error(name+" · Expected a number on row "+(i+1));
      return Number(v);
    });
    return keys?Object.fromEntries(keys.map((k,j)=>[k,n[j]])):n;
  });
}
const instrument={min_range_km:"Minimum range (km)",max_range_km:"Maximum range (km)",tracking_deg_s:"Tracking limit (°/s)",dwell_s:"Minimum dwell (s)",cooldown_s:"Cooldown (s)",duty_percent:"Duty cycle (%)",active_w:"Additional load (W)",data_mbps:"Data generated (Mbit/s)"};
const optics={focal_mm:"Focal length (mm)",pixel_um:"Pixel pitch (µm)",width_px:"Columns (px)",height_px:"Rows (px)",exposure_ms:"Exposure (ms)",max_smear_px:"Maximum smear (px)",min_sun_deg:"Minimum Sun elevation (°)"};
const radio={frequency_mhz:"Frequency (MHz)",tx_dbm:"Transmit power (dBm)",tx_gain_dbi:"TX gain (dBi)",rx_gain_dbi:"RX gain (dBi)",loss_db:"Other losses (dB)",threshold_dbm:"Receiver threshold (dBm)",rate_mbps:"Useful rate (Mbit/s)"};
const maneuver={slew_deg_s:"Slew rate (°/s)",acceleration_deg_s2:"Acceleration (°/s²)",settle_s:"Settling (s)"};
const motion={max_speed_mps:"Speed limit (m/s)",max_climb_mps:"Climb / descent (m/s)",max_turn_deg_s:"Turn limit (°/s)"};
const power={capacity_wh:"Capacity (Wh)",initial_wh:"Initial charge (Wh)",reserve_wh:"Reserve (Wh)",idle_w:"Idle load (W)",generation_w:"Generation (W)"};
const storage={capacity_mb:"Capacity (MB)",initial_mb:"Initial use (MB)"};
const angles=["time","roll_deg","pitch_deg","yaw_deg"], period=["start","end"], way=["time","latitude_deg","longitude_deg","height_m"];
const sampleSettings={
  camera:{focal_mm:50,pixel_um:5,width_px:6000,height_px:4000,exposure_ms:.1},
  link:{frequency_mhz:2200,tx_dbm:40,tx_gain_dbi:15,rx_gain_dbi:30,loss_db:3,threshold_dbm:-110,rate_mbps:5},
};
const warning='<p class="info">Applying enables engineering settings. Selecting J2, projection, eclipse or rate tables upgrades this copy to model 4. Blank limits are disabled. All times are UTC ending in Z.</p>';
function fileRow(name){
  return '<label class="field span">Load headerless CSV<input type="file" accept=".csv,.txt" data-load="'+name+'"></label>';
}
function loadFiles(form){
  for(const node of form.querySelectorAll("[data-load]"))node.onchange=async()=>{
    if(node.files[0])form.elements[node.dataset.load].value=await node.files[0].text();
  };
}
export function dependencies(doc,id,study,trade){
  const family=new Set([id,...Object.keys(doc.sensors).filter(k=>doc.sensors[k].platform===id)]);
  const hits=list=>list.some(k=>family.has(k));
  const analyses=Object.entries(doc.analyses).filter(([,a])=>hits([...a.targets,...a.sensors])).map(([k])=>k);
  const links=[
    ...Object.entries(doc.sensors).filter(([k,s])=>s.target===id||s.platform===id).map(([k])=>"Sensor · "+k),
    ...Object.entries(doc.engineering?.requests||{}).filter(([,r])=>hits([r.target,r.sensor,r.receiver,r.transfer_via])).map(([k])=>"Request · "+k),
    ...[...study?.requirements||[],...study?.objectives||[]].filter(m=>analyses.includes(study.analysis)||hits(Object.values(m.query.where||{}).flat())).map(m=>"Measure · "+m.name),
    ...[...trade?.axes||[],...trade?.uncertainty||[],...study?.sweep?.variables||[]].filter(v=>(v.paths||[v.path]).some(path=>hits(path.split(".")))).map(v=>"Controlled · "+(v.name||v.path))
  ];
  return '<aside class="eng-links"><b>Analysis participation</b><p>'+esc(analyses.join(", ")||"Inactive")+'</p>'+
    (links.length?'<details><summary>Dependencies · '+links.length+'</summary>'+links.map(v=>'<p>'+esc(v)+'</p>').join("")+'</details>':"")+
    '<small>Source · '+esc(doc.sources?.[id]?.file||"Local definition")+'</small></aside>';
}

function advise(form,controls){
  const required=new Set("capacity_wh initial_wh reserve_wh idle_w generation_w capacity_mb initial_mb focal_mm pixel_um width_px height_px exposure_ms frequency_mhz tx_dbm tx_gain_dbi rx_gain_dbi loss_db threshold_dbm rate_mbps".split(" "));
  const positive=new Set("capacity_wh capacity_mb focal_mm pixel_um width_px height_px exposure_ms frequency_mhz rate_mbps max_range_km tracking_deg_s duty_percent slew_deg_s acceleration_deg_s2 max_smear_px max_ground_m".split(" "));
  const defaults={min_range_km:0,dwell_s:0,cooldown_s:0,active_w:0,data_mbps:0,settle_s:0,duty_percent:100};
  for(const el of form.querySelectorAll('#fields input[type=number]')){
    const k=el.name, strict=positive.has(k);
    if(!["min_sun_deg","threshold_dbm","tx_gain_dbi","rx_gain_dbi","tx_dbm"].includes(k))el.min="0";
    if(k==="min_sun_deg"){el.min="-90";el.max="90"}
    if(k==="duty_percent")el.max="100";
    if(k.endsWith("_px")&&k!=="max_smear_px")el.step="1";
    const range=k==="min_sun_deg"?"−90 to 90":strict?(el.max?"0 < value ≤ "+el.max:"Above 0"):el.min==="0"?"0 or more":"";
    const help=document.createElement("small");
    help.textContent=[controls.some(c=>c.path.endsWith("."+k))?"Trade controlled · base value":"",
      required.has(k)?"Required if configured":k in defaults?"Default "+defaults[k]:"Optional",range].filter(Boolean).join(" · ");
    el.after(help);
    if(strict)el.addEventListener("input",()=>el.setCustomValidity(el.value!==""&&el.valueAsNumber<=0?"Enter a positive value.":""));
    el.addEventListener("invalid",()=>{el.closest("details").open=true});
  }
}
export function properties(doc,id,save,study,trade,controls=[]){
  const d=upgrade(doc),sensor=d.sensors[id],site=d.facilities[id];
  const group=sensor?d.engineering.sensors:d.engineering.platforms;
  const obj=group[id]||{};
  const title=(sensor||site||d.satellites[id]).name;
  const additional=sensor?
    '<p>Load synthetic values into a section and review before applying.</p><button type="button" id="sample-camera">Optical example</button> <button type="button" id="sample-link">Radio example</button>'+
    section("Observation constraints",fieldGroup(obj,instrument),true)+
    section("Optical detector",'<small class="span">Fill the first five fields to derive the field of view. Clear all to restore manual geometry.</small>'+fieldGroup(obj.optics,optics)+select("ground_projection","Ground projection",[["off","Off"],["on","WGS 84"]],obj.optics?.ground_projection?"on":"off")+input("max_ground_m","Worst ground sample limit (m)",obj.optics?.max_ground_m??"")+'<output class="span" id="derived"></output>',!!obj.optics)+
    section("Radio link",fieldGroup(obj.radio,radio)+table("rate_table","Minimum margin (dB), useful rate (Mbit/s). Start at 0 dB",obj.radio?.rate_table)+table("pattern","Antenna pattern · off-axis °, attenuation dB",obj.radio?.pattern),!!obj.radio):
    section("Attitude and maneuvers",fieldGroup(obj,maneuver)+table("attitude","Attitude · UTC, roll °, pitch °, yaw °",obj.attitude,angles)+fileRow("attitude"),true)+
    (site?section("Directional mask",table("horizon","Azimuth °, minimum elevation ° · in ascending order",obj.horizon),!!obj.horizon?.length):"")+
    (d.satellites[id]?.orbit?.semimajor_axis_km?section("Orbit dynamics",select("propagator","Propagation",[["","Two-body"],["j2","Secular J2 / mean elements"]],d.satellites[id].orbit.propagator||""),true):"")+
    section("Resources",fieldGroup(obj.power,power)+(!site?select("eclipse","Solar generation",[["off","As supplied"],["on","Scale by illuminated fraction"]],obj.power?.eclipse?"on":"off"):"")+table("generation_profile","Generation steps · seconds into analysis, watts",obj.power?.generation_profile)+fieldGroup(obj.storage,storage),!!(obj.power||obj.storage));
  modal("Engineering · "+title,dependencies(doc,id,study,trade)+warning+additional+section("Operating windows",table("available","Start UTC, end UTC · empty means always available",obj.available,period),!!obj.available?.length),
    "Apply engineering settings",async f=>{
      const v={...obj,...fields(f,sensor?instrument:maneuver),available:readTable(f,"available",period)};
      for(const k of Object.keys(sensor?instrument:maneuver))if(f.get(k)==="")delete v[k];
      for(const [k,keys] of Object.entries(sensor?{optics,radio}:{power,storage})){
        const part=fields(f,keys);
        if(k==="radio"&&f.get("pattern").trim())part.pattern=readTable(f,"pattern");
        if(k==="power"&&f.get("generation_profile").trim())part.generation_profile=readTable(f,"generation_profile");
        if(k==="radio"&&f.get("rate_table")?.trim())part.rate_table=readTable(f,"rate_table");
        if(k==="optics"&&f.get("ground_projection")==="on"){
          part.ground_projection=true;
          if(f.get("max_ground_m"))part.max_ground_m=Number(f.get("max_ground_m"));
        }
        if(k==="power"&&f.get("eclipse")==="on")part.eclipse=true;
        if(part.eclipse||part.ground_projection||part.rate_table)d.model_version=d.scenario_version="4";
        if(Object.keys(part).length)v[k]=part;
        else delete v[k];
      }
      if(!sensor){
        v.attitude=readTable(f,"attitude",angles);
        if(site)v.horizon=readTable(f,"horizon");
      }
      if(f.has("propagator")){
        if(f.get("propagator")){d.satellites[id].orbit.propagator="j2";d.model_version=d.scenario_version="4"}
        else delete d.satellites[id].orbit.propagator;
      }
      group[id]=v;
      await save(d,id);
    },form=>{
      loadFiles(form);
      advise(form,controls);
      if(sensor){
        form.oninput=()=>{
          const {pixel_um:p,focal_mm:f,width_px:w,height_px:h}=fields(new FormData(form),optics);
          $("derived").textContent=p&&f&&w&&h?"Full field "+[w,h].map(n=>(360/Math.PI*Math.atan(n*p/2000/f)).toFixed(3)+"°").join(" × "):"";
        };
        form.oninput();
        for (const [kind,values] of Object.entries(sampleSettings))$("sample-"+kind).onclick=()=>{
          for(const [key,value] of Object.entries(values)){
            form.elements[key].value=value;
            form.elements[key].setCustomValidity("");
            form.elements[key].closest("details").open=true;
          }
          form.oninput();
        };
      }
    });
}
export function duplicate(doc,id,save){
  const src=doc.sensors[id],items=Object.entries({...doc.facilities,...doc.satellites});
  modal("Copy sensor to platforms",'<p>Each copy keeps its own mount and engineering settings. Add the new sensors to an analysis to use them.</p>'+
    items.map(([k,o])=>'<label class="check"><input type="checkbox" name="platform" value="'+esc(k)+'">'+esc(o.name)+'</label>').join(""),
    "Create copies",async f=>{
      const d=structuredClone(doc);
      let next;
      for(const platform of f.getAll("platform")){
        next="sensor_"+crypto.randomUUID().slice(0,8);
        d.sensors[next]={...structuredClone(src),name:src.name.slice(0,144)+" copy",platform,target:null};
        if(d.engineering?.sensors?.[id])d.engineering.sensors[next]=structuredClone(d.engineering.sensors[id]);
      }
      if(!next)throw Error("Select at least one platform.");
      await save(d,next);
    });
}
export function routeEditor(doc,id,api,save,place,kind="aircraft",draft=null){
  const d=upgrade(doc),profile=d.engineering.platforms[id]||{kind};
  const height=profile.kind==="aircraft"?1000:10;
  const initial=profile.route||[doc.interval.start,doc.interval.end].map((time,i)=>({time,latitude_deg:32,longitude_deg:-62+i*.1,height_m:height}));
  const regions=["allowed","exclusion","corridor"];
  modal("Trajectory · "+profile.kind,warning+input("name","Platform name",d.facilities[id]?.name||profile.kind,"text",true)+
    table("route","UTC, latitude °, longitude °, ellipsoidal height m",initial,way)+fileRow("route")+
    '<button type="button" data-draw="route">Pick next waypoint on map</button>'+
    section("Motion limits",fieldGroup(profile,motion),true)+section("Generate a constrained route",
    '<small class="span">Uses the first and last waypoint. Enter polygon vertices as latitude, longitude. Draw the corridor as an allowed polygon. Boundary contact is excluded.</small>'+
    input("seed","Seed",1)+input("segments","Segments",4)+input("spread_deg","Random spread (°)",0)+
    regions.map(k=>table(k,k+" polygon",profile.region?.[k])+
      '<button type="button" data-draw="'+k+'">Add '+k+' vertex on map</button>').join("")+
    '<button type="button" id="generate-route">Preview generated waypoints</button>',!!draft),
    "Save route",async f=>{
      const rows=readTable(f,"route",way);
      if(!rows.length)throw Error("Enter a route first.");
      const first=rows[0];
      d.facilities[id]={name:f.get("name"),role:"Place",minimum_elevation_deg:0,location:{frame:"EPSG:4979",latitude_deg:first.latitude_deg,longitude_deg:first.longitude_deg,ellipsoid_height_m:first.height_m}};
      d.engineering.platforms[id]={...profile,...Object.fromEntries(Object.keys(motion).map(k=>[k,null])),...fields(f,motion),region:Object.fromEntries(regions.map(k=>[k,readTable(f,k)])),route:rows};
      await save(d,id);
    },form=>{
      loadFiles(form);
      if(draft)for(const [k,v] of draft)if(typeof v==="string")form.elements[k].value=v;
      if(!place)form.querySelectorAll("[data-draw]").forEach(b=>b.hidden=true);
      form.querySelectorAll("[data-draw]").forEach(b=>b.onclick=()=>{
        const f=new FormData(form),key=b.dataset.draw;
        $("dialog").close();
        place((lat,lon)=>{
          const row=[lat.toFixed(6),lon.toFixed(6)];
          if(key==="route"){
            const existing=f.get(key).trim().split("\n");
            const stop=existing.pop();
            const a=Date.parse(existing.at(-1)?.split(",")[0]),b=Date.parse(stop.split(",")[0]);
            row.unshift(Number.isFinite(a+b)?new Date((a+b)/2).toISOString():doc.interval.start);row.push(height);
            f.set(key,[...existing,row.join(", "),stop].join("\n"));
          }
          else f.set(key,[f.get(key),row.join(", ")].filter(Boolean).join("\n"));
          routeEditor(doc,id,api,save,place,kind,f);
        });
      });
      $("generate-route").onclick=async()=>{
        try{
          const f=new FormData(form),rows=readTable(f,"route",way);
          const spec={start:rows[0],end:rows.at(-1),limits:{kind:profile.kind,...fields(f,motion)},...fields(f,{seed:0,segments:0,spread_deg:0})};
          for(const k of regions)spec[k]=readTable(f,k);
          const result=await api("route",{spec});
          form.elements.route.value=result.route.map(r=>way.map(k=>r[k]).join(", ")).join("\n");
          $("form-error").textContent="";
          form.elements.route.focus();
        }catch(e){$("form-error").textContent=e.message;}
      };
    });
}

const goals=[["priority","Priority first"],["manual","Manual · locked starts only"],["deadline","Earliest deadline"],["count","Most observations"],["coverage","Maximum collection time"],["energy","Minimum active energy"],["delivery","Data delivery"]];
const fmt=n=>n==null?"—":Number(n.toFixed(5));
const csv=(values)=>values.map(x=>esc(x)).join(" · ");
const grid=(heads,rows)=>'<div class="scroll-grid"><table><thead><tr>'+heads.map(h=>'<th>'+esc(h)+'</th>').join("")+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(v=>'<td>'+esc(v)+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>';
const exportJSON=(download,name,data)=>download(name+".json",JSON.stringify(data,null,2),"application/json");

export function planner(doc,analysis,api,apply,jump,download,goal="priority",results={}){
  const d=upgrade(doc),config=d.engineering,requests=config.requests;
  const study=d.analyses[analysis];
  const label=k=>d.sensors[k]?.name||d.facilities[k]?.name||d.satellites[k]?.name||k;
  const choices=study.sensors.filter(k=>d.sensors[k]).map(k=>[k,label(k)+" · "+label(d.sensors[k].platform)]);
  const targets=study.targets.map(k=>[k,label(k)]);
  const current=results[goal]?.plan;
  const all=Object.values(results).map(({plan:p})=>[p.goal,p.completed,p.priority_total,fmt(p.coverage_s),fmt(p.active_wh),fmt(p.delivered_mb),Object.keys(p.rejected).length]);
  const rerender=(selected=goal)=>planner(doc,analysis,api,apply,jump,download,selected,results);
  function request(id){
    const r=requests[id]||{};
    const radios=choices.filter(([k])=>config.sensors[k]?.radio);
    const collect=choices.filter(([k])=>!config.sensors[k]?.radio);
    modal("Observation request",warning+
      input("id","Request ID",id||"request_"+crypto.randomUUID().slice(0,6),"text",true)+
      select("sensor","Collecting sensor",collect,r.sensor)+select("target","Target",targets,r.target)+
      '<div class="fleet-grid">'+input("duration_s","Duration (s)",r.duration_s??30,"number",true)+input("priority","Priority · higher first",r.priority??1,"number",true)+'</div>'+
      ["earliest","deadline","locked_start"].map((k,i)=>input(k,["Earliest start UTC","Deadline UTC","Lock start UTC for manual placement"][i],r[k]||"","text")).join("")+
      section("Data delivery",select("transfer_via","Radio",[["","No transfer"],...radios],r.transfer_via)+
       select("receiver","Receiving platform",[["","Choose receiver"],...targets],r.receiver)+
       select("interruption","Interruption policy",[["","Choose policy"],["resume","Allow resume"],["continuous","One contact"]],r.interruption),!!r.transfer_via)+
       (id?'<button id="delete-request" type="button">Remove request</button>':""),
      "Save request",async f=>{
        const key=f.get("id").trim();
        if(key!==id&&Object.hasOwn(requests,key))throw Error("Use a unique ID.");
        const value={sensor:f.get("sensor"),target:f.get("target"),priority:+f.get("priority"),duration_s:+f.get("duration_s")};
        for(const k of ["earliest","deadline","locked_start","transfer_via","receiver","interruption"])if(f.get(k))value[k]=f.get(k);
        const draft=structuredClone(d);
        if(id)delete draft.engineering.requests[id];
        draft.engineering.requests={...draft.engineering.requests,[key]:value};
        await apply(draft,analysis);
        planner(draft,analysis,api,apply,jump,download,goal);
      },()=>{
        if(id)$("delete-request").onclick=async()=>{
          const next=structuredClone(d);
          delete next.engineering.requests[id];
          try{await apply(next,analysis);planner(next,analysis,api,apply,jump,download,goal);}
          catch(e){$("form-error").textContent=e.message;}
        };
      });
  }
  function rejected([key,reason]){
    const sensor=requests[key]?.sensor,cooldown=config.sensors?.[sensor]?.cooldown_s;
    const detail=/cooldown/i.test(reason)&&cooldown!=null?" · "+sensor+" cooldown "+cooldown+" s (sensor settings)":"";
    return '<p class="warn">'+esc(key+" · "+reason+detail)+' <button type="button" data-conflict="'+esc(key)+'">Inspect conflict</button></p>';
  }
  const timeline=current?'<h3>Schedule · '+esc(goal)+'</h3>'+
    current.tasks.map((t,i)=>'<button type="button" class="chooser" data-slot="'+i+'">'+csv([t.request,t.transfer?"Transfer":"Acquire",label(t.target)])+'<small>'+csv([t.start,t.stop,fmt(t.mb)+" MB"])+'</small></button>').join("")+
    Object.entries(current.rejected).map(rejected).join("")+
    '<p>Acquired '+fmt(current.collected_mb)+' MB · Downlinked '+fmt(current.delivered_mb)+' MB · Processing requires a separate model.</p><button type="button" id="try-strategy">Try another strategy</button>'+
    Object.entries(current.deliveries).map(([k,v])=>'<p>'+csv([k,fmt(v.delivered_mb)+" MB received",fmt(v.remaining_mb)+" MB remaining",v.completion_utc||v.reason])+'</p>').join("")+
    Object.entries(current.resources).map(([k,trace])=>'<details><summary>'+esc(label(k))+' · Battery and storage</summary>'+grid(["UTC","Battery Wh","Storage MB"],trace.map(t=>[t.time,fmt(t.battery_wh),fmt(t.storage_mb)]))+'</details>').join(""):"";
  modal("Observation planner",'<p>'+esc(study.name)+' · Define a request per acquisition. Click a request to edit or lock its UTC start.</p>'+
    Object.entries(requests).map(([id,r])=>'<button type="button" class="chooser" data-request="'+esc(id)+'">'+csv([id,label(r.sensor)+" → "+label(r.target),r.duration_s+" s","Priority "+r.priority])+'<small>'+esc(r.locked_start||"Automatic placement")+'</small></button>').join("")+
    '<button type="button" id="new-request">Add request</button>'+
    select("goal","Scheduling strategy",goals,goal)+
    '<small>Greedy placement. Run several strategies here to compare the same requests. Manual mode checks locked starts.</small>'+
    (all.length?grid(["Goal","Acquired","Priority","Time s","Active Wh","Delivered MB","Skipped"],all)+'<button type="button" id="plan-export">Export plans</button>':"")+timeline,
    "Build schedule",async f=>{
      if(!Object.keys(requests).length)throw Error("Add an observation request first.");
      const strategy=f.get("goal");
      results[strategy]=await api("plan",{scenario:d,analysis,goal:strategy});
      if($("new-request"))rerender(strategy);
    },form=>{
      for(const b of form.querySelectorAll("[data-conflict]"))b.onclick=()=>{
        const sensor=requests[b.dataset.conflict]?.sensor;
        const slots=Array.from(form.querySelectorAll("[data-slot]")).filter(btn=>current.tasks[+btn.dataset.slot].sensor===sensor);
        if(slots.length)slots[0].focus();else request(b.dataset.conflict);
      };
      if($("try-strategy"))$("try-strategy").onclick=()=>form.querySelector('[name="goal"]').focus();
      $("new-request").onclick=()=>request(null);
      for(const b of form.querySelectorAll("[data-request]"))b.onclick=()=>request(b.dataset.request);
      for(const b of form.querySelectorAll("[data-slot]"))b.onclick=()=>{
        const t=current.tasks[+b.dataset.slot];
        $("dialog").close();
        jump(t.start,t.sensor,t.target);
      };
      if($("plan-export"))$("plan-export").onclick=()=>exportJSON(download,"plans",results);
    });
}

function variableOptions(doc,analysis){
  const paths=[];
  function visit(obj,path){
    if(typeof obj==="number"||typeof obj==="string"&&obj.endsWith("Z")&&Number.isFinite(Date.parse(obj))){
      paths.push([path,path+" · "+obj+(typeof obj==="string"?" (offset s)":"")]);
    }else if(obj&&typeof obj==="object"){
      for(const [k,v] of Object.entries(obj)){
        if(!["record","rows","earth_orientation"].includes(k))visit(v,path+"."+k);
        if(paths.length>=3000)break;
      }
    }
  }
  for(const k of ["facilities","satellites","sensors","engineering"])visit(doc[k],k);
  paths.push(["analyses."+analysis+".platform_count","Active platform count · first N selected platforms"]);
  return paths;
}
export function variants(doc,analysis,api,apply,download){
  const paths=variableOptions(doc,analysis);
  const defaultPath=paths.find(([k])=>k.endsWith("minimum_elevation_deg"))?.[0]||paths[0][0];
  let previous="",batch=null;
  modal("Generate variants",'<p>Sample editable design inputs. Timestamp variations use offsets in seconds. Preview before running.</p>'+
    '<div class="fleet-grid">'+input("seed","Seed",73,"number",true)+input("count","Variants (1–100)",5,"number",true)+'</div>'+
    '<div id="variables"></div><button type="button" id="add-variable">Add variable</button>'+
    select("goal","Planner goal if requests exist",goals,"priority")+
    '<div id="batch" aria-live="polite"></div>',"Preview variants",async f=>{
      const variables=[...document.querySelectorAll("#variables fieldset")].map((row,i)=>{
        const data=key=>f.getAll(key)[i],num=k=>{
          if(!data(k))throw Error("Fill in the selected distribution parameters.");
          return Number(data(k));
        };
        const path=data("path"),type=data("type");
        if(type==="discrete"){
          if(data("choices").split(",").some(v=>!v.trim()||!Number.isFinite(+v)))throw Error("Enter numeric choices.");
          return {path,choices:data("choices").split(",").map(Number)};
        }
        return {path,low:num("low"),high:num("high"),...(type==="normal"?{mean:num("mean"),sigma:num("sigma")}:{})};
      });
      const spec={variables,seed:+f.get("seed"),count:+f.get("count")},goal=f.get("goal"),signature=JSON.stringify([spec,goal]);
      const preview=signature!==previous;
      const next=await api("campaign",{scenario:doc,analysis,spec,goal,preview});
      if(!$("batch"))return;
      batch=next;
      previous=signature;
      $("submit").textContent="Run campaign";
      $("batch").innerHTML='<h3>'+(preview?"Workload preview":"Campaign results")+'</h3><p>'+batch.estimated.toLocaleString()+' / '+batch.limit.toLocaleString()+
       ' estimated evaluations · '+batch.runs.filter(r=>r.error).length+' failed</p>'+
       (batch.summary?grid(["Metric","Min","P05","Median","P95","Max"],Object.entries(batch.summary).map(([k,m])=>[k,...["min","p05","p50","p95","max"].map(n=>fmt(m[n]))])):"")+
       '<button type="button" id="export-batch">Export inputs and results</button>'+
       batch.runs.map((r,i)=>r.error?'<p class="warn">'+esc((i+1)+" · "+r.error)+'</p>':'<button type="button" class="chooser" data-variant="'+i+'">Apply variant '+(i+1)+'<small>'+esc(Object.entries({...r.draws,...r.metrics}).map(([k,v])=>k+" = "+fmt(v)).join(" · "))+'</small></button>').join("");
      $("export-batch").onclick=()=>exportJSON(download,"variants",batch);
      for(const b of $("batch").querySelectorAll("[data-variant]"))b.onclick=async()=>{
        try{await apply(batch.runs[+b.dataset.variant].scenario,analysis);$("dialog").close();}
        catch(e){$("form-error").textContent=e.message;}
      };
      $("batch").scrollIntoView({block:"nearest"});
      return false;
    },form=>{
      function add(){
        const node=document.createElement("fieldset");
        node.innerHTML=select("path","Design input",paths,defaultPath)+
          select("type","Distribution",[["uniform","Uniform"],["normal","Bounded normal"],["discrete","Discrete choices"]],"uniform")+
          '<div class="fleet-grid" data-range>'+input("low","Lower bound",5)+input("high","Upper bound",20)+'</div>'+
          '<div class="fleet-grid" data-normal hidden>'+input("mean","Mean",12)+input("sigma","Standard deviation",2)+'</div>'+
          '<div data-choices hidden>'+input("choices","Comma-separated choices","5, 10, 20","text")+'</div><button type="button">Remove</button>';
        const type=node.querySelector('[name="type"]');
        type.onchange=()=>{
          node.querySelector("[data-normal]").hidden=type.value!=="normal";
          node.querySelector("[data-choices]").hidden=type.value!=="discrete";
          node.querySelector("[data-range]").hidden=type.value==="discrete";
        };
        node.querySelector("button").onclick=()=>{node.remove();form.oninput();};
        $("variables").append(node);
      }
      add();
      form.oninput=()=>{previous="";$("submit").textContent="Preview variants";$("batch").replaceChildren();};
      $("add-variable").onclick=()=>{add();form.oninput();};

    });
}
