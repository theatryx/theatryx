import { $, esc, constellationGroups } from "./forms.js";

const views = ["all", "sensors", "analyses"];
const labels = {
  aircraft: "Aircraft", vehicle: "Ground vehicle", vessel: "Vessel",
  spacecraft: "Spacecraft", fixed: "Ground site"
};

export function platformType(doc, id) {
  if (doc.satellites[id]) return "Satellite";
  const type = doc.engineering?.platforms?.[id]?.kind;
  return labels[type] || doc.facilities[id]?.role || "Ground site";
}

export function sensorType(doc, id) {
  const config = doc.engineering?.sensors?.[id];
  if (config?.optics) return "Optical";
  if (config?.radio) return "Radio";
  return doc.sensors[id].mount.mode === "tracking" ? "Tracking" : "Fixed";
}

// Keep navigation state separate from the scenario, its revision and undo history.
export function scenarioTree({ choose, actions, rename, inventory, include, canNavigate }) {
  const tree = $("tree"), search = $("search"), activeOnly = $("tree-active");
  let doc, selected, active, view, opened, lastSelected, pairs;
  let models=[];
  const folded = new Set();

  function reset() {
    view = "all";
    opened = new Map();
    folded.clear();
    pairs=null;
    lastSelected = null;
    search.value = "";
    activeOnly.checked = false;
    tree.scrollTop = 0;
  }
  reset();

  function switchView(next) {
    view = next;
    search.value = "";
    tree.scrollTop = 0;
    draw();
  }
  for (const key of views) $("tree-" + key).onclick = () => switchView(key);
  activeOnly.onchange = () => draw();
  search.oninput = () => draw();
  search.onkeydown = event => {
    if (event.key === "Escape") {
      event.preventDefault();
      search.value = "";
      draw();
    } else if (event.key === "Enter" || event.key === "ArrowDown") {
      event.preventDefault();
      const first = visible().find(el => el.dataset.select);
      if (event.key === "Enter") first?.click();
      else first?.focus();
    }
  };

  function visible() {
    return [...tree.querySelectorAll("summary,[data-select],[data-related],[data-pair-sensor]")]
      .filter(el => el.getClientRects().length);
  }

  tree.onkeydown = event => {
    const row = event.target;
    if (event.key === "Escape") {
      search.focus();
      return;
    }
    if (row.dataset.select && event.key === "F2") {
      event.preventDefault();
      rename(row.dataset.select);
      return;
    }
    if (!["ArrowDown","ArrowUp","Home","End","ArrowLeft","ArrowRight"].includes(event.key)) return;
    const items = visible(), i = items.indexOf(row);
    if (i === -1) return;
    event.preventDefault();
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      const right = event.key === "ArrowRight";
      const toggle = row.parentElement.querySelector("[data-fold]");
      if (row.dataset.select && toggle && (toggle.getAttribute("aria-expanded")==="true")!==right) {
        toggle.click();
        return;
      }
      const branch = row.matches("summary") ? row.parentElement : null;
      if (branch && branch.open !== right) row.click();
      else if (right) items[i+1]?.focus();
      else (branch || row).parentElement.closest("details")?.querySelector("summary").focus();
      return;
    }
    const next = { Home: 0, End: items.length-1, ArrowDown: i+1, ArrowUp: i-1 };
    items[next[event.key]]?.focus();
  };

  for (const expand of [true, false]) {
    $("tree-" + (expand ? "expand" : "collapse")).onclick = () => {
      if (!search.value.trim()) {
        folded.clear();
        if (!expand) for (const s of Object.values(doc.sensors)) folded.add(s.platform);
        draw();
      }
      for (const node of tree.querySelectorAll("details")) {
        node.open = expand;
        if (!search.value.trim()) opened.set(node.dataset.branch, expand);
      }
    };
  }
  tree.oncontextmenu = event => {
    const button = event.target.closest("[data-select]");
    if (button) {
      event.preventDefault();
      actions(button.dataset.select);
    }
  };
  tree.onclick = event => {
    const el = event.target.closest("button,summary");
    if (!el) return;
    const d = el.dataset;
    if (el.matches("summary")) {
      if (!search.value.trim()) opened.set(el.parentElement.dataset.branch, !el.parentElement.open);
    } else if (d.fold) {
      const close = !folded.has(d.fold);
      if (close) folded.add(d.fold);
      else folded.delete(d.fold);
      el.setAttribute("aria-expanded", String(!close));
      el.textContent = close ? "▸" : "▾";
      el.parentElement.nextElementSibling.hidden = close;
    } else if (d.actions) actions(d.actions);
    else if (d.pairSensor) reveal(d.pairSensor,d.pairTarget);
    else if (el.id==="tree-include") {
      const ids=[...tree.querySelectorAll("[data-select]")].map(r=>r.dataset.select);
      include(ids);
    }
    else if (d.select) choose(d.select);
    else if (d.related) reveal(d.related);
    else if (el.id === "tree-clear") {
      activeOnly.checked = false;
      switchView("all");
    } else if (el.id === "tree-imports") inventory();
  };

  function reveal(id,target=null) {
    if (!canNavigate()) return;
    view = "all";
    search.value = "";
    activeOnly.checked = false;
    lastSelected = null;
    choose(id,target);
    draw(true);
  }

  function draw(revealCurrent = false) {
    const focus = document.activeElement.dataset.select;
    const scroll = tree.scrollTop;
    const term = search.value.trim().toLowerCase();
    const inAnalysis = doc.analyses[active];
    if (revealCurrent && doc.sensors[selected]) folded.delete(doc.sensors[selected].platform);
    activeOnly.disabled = !inAnalysis;
    if (!inAnalysis) activeOnly.checked = false;
    const restricted = activeOnly.checked;
    const sensors = new Set(inAnalysis?.sensors), targets = new Set(inAnalysis?.targets);
    const hosts = new Set([...sensors].map(k => doc.sensors[k]?.platform));
    const platforms = {...doc.facilities, ...doc.satellites};
    const byParent = new Map();
    for (const [id,s] of Object.entries(doc.sensors)) {
      if (!byParent.has(s.platform)) byParent.set(s.platform, []);
      byParent.get(s.platform).push(id);
    }
    const matches = (...fields) => !term || fields.some(x => x?.toLowerCase().includes(term));
    const family = id => [id,platforms[id].name,platformType(doc,id),platforms[id].constellation];
    const matchSensor = id => {
      const s = doc.sensors[id];
      return (!restricted || sensors.has(id)) &&
        matches(id,s.name,sensorType(doc,id),...family(s.platform));
    };

    function branch(key, title, rows, count, extra="", expanded=true) {
      if (!rows) return "";
      const open = term || (opened.get(key) ?? expanded);
      return `<details data-branch="${esc(key)}" ${extra} ${open ? "open" : ""}>
        <summary><span>${esc(title)}</span> <small>${count}</small></summary>${rows}</details>`;
    }

    function row(id,obj,type,meta,child=false,fold=false) {
      const current = id === selected;
      const toggle = fold && !term ? `<button class="fold" data-fold="${esc(id)}"
        aria-label="Toggle attached sensors" aria-describedby="object-${esc(id)}"
        aria-expanded="${!folded.has(id)}">${folded.has(id)?"▸":"▾"}</button>` : "";
      const role = id === active ? "Active" : sensors.has(id) ? "Input" :
        targets.has(id) ? "Target" : "";
      const label = [obj.name,type,meta,role,id].filter(Boolean).join(" · ");
      return `<div class="object-line ${child ? "nested" : ""}">
        ${toggle}<button data-select="${esc(id)}" class="tree-row ${id===active?"active":""}"
          aria-label="${esc(obj.name)}" aria-current="${current}" title="${esc(label)}">
          <span class="object-text" id="object-${esc(id)}"><span>${esc(obj.name)}</span>
          <small>${esc([type,meta].filter(Boolean).join(" · "))}</small></span>
          ${role ? '<span class="object-role">'+role+'</span>' : ""}
        </button>
        <button data-actions="${esc(id)}" aria-haspopup="dialog"
          title="Actions for ${esc(obj.name)}" aria-label="Object actions" aria-describedby="object-${esc(id)}">•••</button>
      </div>`;
    }

    function sensor(id, child=false) {
      const s=doc.sensors[id];
      const instrument=doc.engineering?.sensors?.[id];
      const detail=instrument?.optics ? instrument.optics.focal_mm+" mm focal length" :
        instrument?.radio ? instrument.radio.rate_mbps+" Mbit/s" :
        s.mount.half_angle_deg+"° half-angle";
      return row(id,s,sensorType(doc,id),child ? detail : platforms[s.platform].name,child);
    }
    function platform(id) {
      const children = byParent.get(id) || [];
      const visible = children.filter(matchSensor);
      if (restricted && !hosts.has(id) && !targets.has(id)) return "";
      if (!visible.length && !matches(...family(id))) return "";
      const count=children.length;
      const parent = row(id,platforms[id],platformType(doc,id),
        count ? count+" sensor"+(count===1?"":"s") : "",false,visible.length);
      if (!visible.length) return parent;
      return parent + `<div ${!term && folded.has(id)?"hidden":""}>`+
        visible.map(k => sensor(k,true)).join("")+"</div>";
    }
    function analysis(id) {
      const a = doc.analyses[id];
      if (restricted && id !== active) return "";
      const members = [...a.sensors,...a.targets];
      const relatedName = k => doc.sensors[k]?.name || platforms[k]?.name || doc.sources?.[k]?.name || k;
      if (!matches(id,a.name) && !(view==="analyses" && members.some(k=>matches(k,relatedName(k))))) return "";
      const line = row(id,a,a.sensors.length+(a.sensors.length===1?" sensor":" sensors"),a.targets.length+(a.targets.length===1?" target":" targets"));
      if (view !== "analyses") return line;
      const links = members.map(k => {
        const type = a.sensors.includes(k) ? "Sensor" : "Target";
        if (!doc.sensors[k] && !platforms[k]) return '<p>'+esc(relatedName(k))+' · needs input</p>';
        return `<button class="related" data-related="${esc(k)}">${type} · ${esc(relatedName(k))}</button>`;
      }).join("");
      const inputs = branch("inputs:"+id,"Configured inputs",links,members.length,"",id===active);
      if (id!==active || !pairs) return line+inputs;
      const buttons = pairs.map(([sid,tid]) =>
        `<button class="related" data-pair-sensor="${esc(sid)}" data-pair-target="${esc(tid)}"
          title="Inspect this pair at the current map time">${esc(relatedName(sid))} → ${esc(relatedName(tid))}</button>`
      ).join("");
      return line+inputs+branch("pairs:"+id,"Compatible pairs",buttons,pairs.length);
    }

    for (const key of views) $("tree-"+key).setAttribute("aria-pressed",key===view);
    let html = "";
    if (view === "all") {
      const sites = Object.keys(doc.facilities);
      const mobile = id => ["vehicle","vessel","aircraft"].includes(doc.engineering?.platforms?.[id]?.kind);
      for (const [key,title,ids] of [
        ["facilities","Ground sites",sites.filter(k=>!mobile(k))],
        ["mobile","Moving platforms",sites.filter(mobile)],
        ["satellites","Satellites",Object.keys(doc.satellites)]
      ]) {
        const rows = ids.filter(k=>!doc.satellites[k]?.constellation).map(platform).filter(Boolean);
        let count=rows.length;
        if (key==="satellites") for (const [name, members] of constellationGroups(doc)) {
          const fleet = members.map(platform).filter(Boolean);
          count += fleet.length;
          rows.push(branch("fleet:"+name,name,fleet.join(""),fleet.length,
            `class="fleet-tree" data-constellation="${esc(name)}"`,false));
        }
        html+=branch(key,title,rows.join(""),count,`data-group="${key}"`);
      }
    }
    if (view === "sensors") {
      const ids = [...byParent.values()].flat().filter(matchSensor);
      const rows = ids.map(k=>sensor(k));
      const additions = ids.filter(id=>!sensors.has(id));
      html=branch("sensors","Sensors by platform",rows.join(""),rows.length);
      if (inAnalysis && additions.length) {
        html+=`<button id="tree-include">Add ${additions.length} matching sensor${additions.length===1?"":"s"} to analysis…</button>`;
      }
    } else {
      const rows = Object.keys(doc.analyses).map(analysis).filter(Boolean);
      html+=branch("analyses","Analyses",rows.join(""),rows.length);
    }
    const imports=Object.keys(doc.sources||{}).length;
    if (imports && view==="all") html+=`<button id="tree-imports">Imported objects (${imports})</button>`;
    if (!html) html = term || restricted ?
      '<p>No matches</p><button id="tree-clear">Clear filters</button>' :
      '<p class="muted">No '+(view==="all"?"platforms":view)+' yet. Use the add buttons below.</p>';
    if(models.length){
      const requests=Object.entries(doc.engineering?.requests||{}).filter(([,r])=>
        r.transfer_via && [active,r.sensor,r.target,r.transfer_via,r.receiver,doc.sensors[r.sensor]?.platform].includes(selected));
      if(requests.length)html+='<p class="muted">After delivery · '+esc(requests.map(([k])=>k).join(", "))+' → '+esc(models.map(m=>m.identity.id).join(", "))+'</p>';
    }
    tree.innerHTML = html;
    const current = tree.querySelector('[aria-current="true"]');
    if (revealCurrent && current && !term) {
      for (let node=current.closest("details");node;node=node.parentElement.closest("details")) {
        node.open=true;
        opened.set(node.dataset.branch,true);
      }
    }
    tree.scrollTop=scroll;
    if (current && (focus === selected || revealCurrent)) {
      if (focus===selected) current.focus({preventScroll:true});
      if (revealCurrent && current.getClientRects().length) {
        const a=current.getBoundingClientRect(), b=tree.getBoundingClientRect();
        if(a.bottom>b.bottom) tree.scrollTop+=a.bottom-b.bottom;
        if(a.top<b.top) tree.scrollTop-=b.top-a.top;
      }
    }
  }

  return {reset,reveal,
    setPairs(next) {
      pairs=next;
      if (view==="analyses") draw();
    },
    update(next,selection,analysis,validPairs,enabled=[]) {
    models=enabled;
    pairs=validPairs;
    if (doc!==next) {
      const fleets=constellationGroups(next);
      for (const key of folded) if (!next.facilities[key] && !next.satellites[key]) folded.delete(key);
      for (const key of opened.keys()) {
        if (key.startsWith("fleet:") && !fleets.has(key.slice(6))) opened.delete(key);
      }
    }
    doc=next;selected=selection;active=analysis;
    draw(selected!==lastSelected);
    lastSelected=selected;
  }};
}

export const value = v => v===undefined?"Absent":v===null?"Not set":Array.isArray(v)?(v.length?v.map(x=>typeof x==="object"?JSON.stringify(x):x).join(", "):"None"):typeof v==="object"?JSON.stringify(v):String(v);
const units = {deg:"°",deg_s:"°/s",deg_s2:"°/s²",ms:"ms",km:"km",s:"s",m:"m",mps:"m/s",w:"W",wh:"Wh",mb:"MB",mbps:"Mbit/s",dbm:"dBm",mhz:"MHz",dbi:"dBi",db:"dB",mm:"mm",um:"µm",px:"px",percent:"%"};
export function title(key) {
  const ending=Object.keys(units).find(k=>key.endsWith("_"+k));
  const name=(ending?key.slice(0,-ending.length-1):key).replaceAll("_"," ");
  return name.charAt(0).toUpperCase()+name.slice(1)+(ending?" ("+units[ending]+")":"");
}
export function fields(data) {
  return Object.entries(data).map(([k,v])=>{
    if(v && typeof v==="object" && !Array.isArray(v))
      return '<details open><summary>'+esc(title(k))+'</summary>'+fields(v)+'</details>';
    if(Array.isArray(v)&&v.length && (v.length>8||typeof v[0]==="object"))
      return '<details><summary>'+esc(title(k))+' · '+v.length+'</summary><pre>'+esc(JSON.stringify(v,null,2))+'</pre></details>';
    return '<div class="arch-field" data-field="'+esc(k)+'"><span>'+esc(title(k))+'</span><strong>'+esc(value(v))+'</strong></div>';
  }).join("");
}
export function differences(before,after,path=[],rows=[]) {
  if(before===after)return rows;
  if(before && after && typeof before==="object" && typeof after==="object" && !Array.isArray(before) && !Array.isArray(after)){
    for(const key of new Set([...Object.keys(before),...Object.keys(after)]))
      differences(before[key],after[key],[...path,key],rows);
  } else if(JSON.stringify(before)!==JSON.stringify(after)) rows.push({path,before,after});
  return rows;
}
