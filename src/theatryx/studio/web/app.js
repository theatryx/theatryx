import {equipment} from "./equipment.js";
import {
  $,
  esc,
  modal,
  menu,
  scenarioForm,
  propertiesForm,
  facilityForm,
  satelliteForm,
  constellationForm,
  sensorForm,
  analysisForm,
} from "./forms.js";
import {
  initMap,
  locate,
  update as mapUpdate,
  placeFacility,
  cancelPlace,
} from "./map.js";
import { scenarioTree } from "./explorer.js";
import { importStudy, inventory } from "./import.js";
import { catalogForm } from "./catalog.js";
import { savedRuns } from "./runs.js";
import { resultPanel } from "./results.js";
import { setupWorkspace } from "./workspace.js";

import { properties as advanced, routeEditor, duplicate, upgrade, planner, variants } from "./engineering.js";
import { workspace as missionWorkspace } from "./mission.js";
import { browse, guide, presets } from "./studies.js";

let doc = null,
  libraryId = null,
  revision = null,
  saved = "",
  selected = null,
  paths = {},
  pathKey = "",
  sceneGeneration = 0;
let pairTarget = null,
  time = 0,
  playing = null,
  report = null,
  runInputs = "",
  running = false,
  noticeTimer,
  session = 0;
const collections = ["facilities", "satellites", "sensors", "analyses"];
const names = {
  facilities: "Facility",
  satellites: "Satellite",
  sensors: "Sensor",
  analyses: "Analysis",
};
const copy = (o) => structuredClone(o);
let active = null, pending = false, checked = null, checkGeneration = 0, failure = "";
const panel = resultPanel(api, safe, download, inspectEvent, openSnapshot);
const restoreWorkspace = setupWorkspace(api, notify);
let undoStack = [], redoStack = [], draftId = null, sequence = 0;
function autosave(value) {
  if (draftId)
    return api("draft", {
      id: draftId,
      seq: ++sequence,
      scenario: value,
    }).catch((e) => notify("Draft recovery unavailable. " + e.message));
}
function historyMove(back) {
  const from = back ? undoStack : redoStack,
    to = back ? redoStack : undoStack;
  if (!from.length) return;
  to.push(doc);
  doc = normalize(from.pop());
  if (!kind(selected)) selected = null;
  autosave(dirty() ? doc : null);
  render();
}
function normalize(d) {
  for (const k of collections) d[k] = Object.assign(Object.create(null), d[k]);
  return d;
}
const kind = (id) => collections.find((k) => Object.hasOwn(doc[k], id));
const item = (id) => doc[kind(id)]?.[id];
const dirty = () => doc && JSON.stringify(doc) !== saved;
function notify(message) {
  clearTimeout(noticeTimer);
  $("notice").textContent = message;
  $("notice").hidden = false;
  noticeTimer = setTimeout(() => ($("notice").hidden = true), 7000);
}
import {tracked} from "./progress.js";
$("detail").onchange=checkAnalysis;
async function api(path, body) {
  if (["run","plan","campaign"].includes(path)&&!body.token) {
    const host=$("dialog").open ? $("fields") : $("run-state").parentElement;
    return tracked(api,path,{...body,detail:$("detail").value},host);
  }
  if (body !== undefined) return request(path, body);
  try {
    return await request(path);
  } catch (error) {
    if (!(error instanceof TypeError)) throw error;
    await new Promise((resolve) => setTimeout(resolve, 200));
    return request(path);
  }
}
async function request(path, body) {
  const res = await fetch(
    "/api/" + path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Theatryx": "studio",
          },
          body: JSON.stringify(body),
        },
  );
  const value = await res.json();
  if (!res.ok) throw Error(value.error || res.statusText);
  return value;
}
function safe(fn) {
  return async (...args) => {
    try {
      await fn(...args);
    } catch (err) {
      notify(err.message);
    }
  };
}
function download(filename, body, type) {
  const url = URL.createObjectURL(new Blob([body], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function guard(action) {
  if (!dirty()) return action();
  modal(
    "Leave unsaved changes?",
    "<p>You can save your scenario in the editor or discard your changes.</p>",
    "Discard changes",
    async () => {
      await autosave(null);
      await action();
    },
  );
}
function stop() {
  clearInterval(playing);
  playing = null;
  $("play").textContent = "▶";
  $("play").setAttribute("aria-label", "Play scenario");
}
const compact=matchMedia("(max-width: 1050px)");
compact.addEventListener("change",()=>{
  if(compact.matches&&doc)showPane(pending?"properties":report?"results":"explorer");
});
function showPane(pane){
  $("editor").dataset.pane=pane;
  for(const button of $("compact-views").children)
    button.setAttribute("aria-pressed",String(button.id==="pane-"+pane));
}
for(const button of $("compact-views").children)button.onclick=()=>showPane(button.id.slice(5));
$("review-run").onclick=()=>{
  showPane("results");
  const current=$("result-tabs").querySelector('[aria-pressed=true]');
  missionUI.stage(current?.textContent==="Compare"?"Compare":"Results",doc.name);
  current?.focus();
};
function openDoc(d, id = null, rev = null, initial = null, keepStudy = false) {
  missionUI.reset(d,keepStudy);
  showPane("explorer");$("review-run").hidden=true;
  missionExample=null;missionOrigin=null;$("return-study").hidden=true;
  $("detail").value="full";
  $("guide").hidden = true;
  $("notice").hidden = true;
  stop();
  cancelPlace();
  ++session;
  undoStack = [];
  redoStack = [];
  draftId = crypto.randomUUID();
  sequence = 0;
  active = Object.hasOwn(d.analyses, initial) ? initial : Object.keys(d.analyses)[0] || null;
  panel.reset();
  restoreWorkspace();
  checked = null;
  pending = false;
  failure = "";
  navigatorPane.reset();
  $("preflight").open = false;
  running = false;
  doc = normalize(d);
  libraryId = id;
  revision = rev;
  saved = id ? JSON.stringify(doc) : "";
  selected = initial || active;
  time = 0;
  paths = {};
  pathKey = "";
  pairTarget = null;
  report = null;
  $("library").hidden = true;
  $("editor").hidden = false;
  $("file-actions").hidden = false;
  $("time").value = 0;
  render();
}
async function library() {
  stop();
  cancelPlace();
  const current = ++session;
  ++sceneGeneration;
  doc = null;
  ++checkGeneration;
  panel.reset();
  running = false;
  report = null;
  saved = "";
  $("save-state").textContent = "";
  $("scenario-title").textContent = "";
  $("file-actions").hidden = true;
  $("editor").hidden = true;
  // Clear the previous list before showing the library, even on a slow refresh.
  $("saved-list").replaceChildren();
  $("drafts").hidden = true;
  $("library").hidden = false;
  missionUI.home();
  const rows = await api("library");
  const drafts = await api("drafts");
  if (session !== current) return;
  $("drafts").hidden = !drafts.length;
  $("drafts").onclick = () =>
    menu(
      "Recover a draft",
      drafts.map((r) => [
        r.name,
        r.updated,
        safe(async () => {
          const d = await api("drafts/" + r.id);
          if (session !== current) return;
          if (!d) throw Error("Draft is no longer available");
          openDoc(d);
          await autosave(doc);
          await api("draft", { id: r.id, seq: r.seq + 1, scenario: null });
        }),
      ]),
    );
  $("saved-list").innerHTML = rows.length
    ? rows
        .map(
          (r) =>
            `<button class="saved-row" data-doc="${esc(r.id)}"><span class="symbol">▤</span><strong>${esc(r.name)}</strong><small>${esc(r.updated.slice(0, 16).replace("T", " "))} UTC</small><span aria-hidden="true">→</span></button>`,
        )
        .join("")
    : '<p class="empty">Your saved scenarios will appear here.</p>';
  document.querySelectorAll("[data-doc]").forEach(
    (b) =>
      (b.onclick = safe(async () => {
        const d = await api("document/" + b.dataset.doc);
        if (session !== current) return;
        openDoc(d.scenario, d.id, d.revision);
      })),
  );
}
async function store(asNew = false, name) {
  const current = session,
    snapshot = copy(doc);
  if (name) snapshot.name = name;
  const data = await api("save", {
    scenario: snapshot,
    id: asNew ? null : libraryId,
    revision: asNew ? null : revision,
  });
  if (session !== current) return;
  if (name) doc.name = name;
  libraryId = data.id;
  revision = data.revision;
  saved = JSON.stringify(snapshot);
  await autosave(dirty() ? doc : null);
  updateToolbar();
  notify("Scenario saved to your library.");
}
function saveAs() {
  modal(
    "Save scenario as",
    `<label class="field">Name<input name="name" required maxlength="150" value="${esc(doc.name + " copy")}"></label>`,
    "Save copy",
    (f) => store(true, f.get("name").trim()),
  );
}
async function apply(d, id) {
  d.scenario_version = d.model_version==="4"?"4":d.engineering ? "3" : "2";
  const current = session;
  await api("validate", { scenario: d });
  if (current !== session) return;
  cancelPlace();
  undoStack.push(doc);
  if (undoStack.length > 40) undoStack.shift();
  redoStack = [];
  doc = normalize(d);
  pending = false;
  $("notice").hidden = true;
  if (id && doc.analyses[id]) activate(id);
  selected = id;
  pairTarget = null;
  render();
  await autosave(doc);
}
function setObj(group, id, obj) {
  const d = copy(doc);
  d[group][id] =
    group === "satellites" && d.satellites[id]?.constellation
      ? { ...obj, constellation: d.satellites[id].constellation }
      : obj;
  return apply(d, id);
}
function buildConstellation() {
  constellationForm(doc, async (settings) => {
    const before = doc;
    const updated = await api("constellation", {
      scenario: before,
      ...settings,
    });
    if (doc !== before)
      throw Error("The scenario changed. Open the builder again.");
    const members = Object.keys(updated.satellites).filter(
      (id) => !Object.hasOwn(before.satellites, id),
    );
    await apply(updated, members[0]);
    notify(`Added ${members.length} satellites to ${settings.name}.`);
  });
}
function newId(prefix) {
  return prefix + "_" + crypto.randomUUID().replaceAll("-", "").slice(0, 12);
}
function sourceOrbit(id, mode) {
  const old = doc.satellites[id];
  const tle = mode === "tle";
  const help = tle
    ? "Paste both 69-character TLE lines, including checksums. Propagation uses SGP4 in TEME."
    : "Supply GCRS Cartesian states. The model interpolates linearly within the supplied times.";
  modal(
    tle ? "Satellite from TLE" : "Satellite from CSV",
    '<label class="field">Name<input name="name" required maxlength="150" value="' +
      esc(old?.name || "New satellite") +
      '"></label><p>' +
      help +
      "</p>" +
      (tle
        ? '<label class="field">Two-line element set<textarea name="lines" rows="4" required>' +
          esc(
            old?.orbit.line1
              ? [old.orbit.line1, old.orbit.line2].join("\n")
              : "",
          ) +
          "</textarea></label>"
        : '<p><code>time_utc,x_m,y_m,z_m,vx_m_s,vy_m_s,vz_m_s</code></p><input type="file" name="file" accept=".csv" required>'),
    old ? "Apply changes" : "Add satellite",
    async (f) => {
      let orbit;
      if (tle) {
        const lines = f.get("lines").trimEnd().split(/\r?\n/);
        if (lines.length !== 2) throw Error("Paste exactly two TLE lines");
        orbit = { frame: "TEME", line1: lines[0], line2: lines[1] };
      } else {
        const file = f.get("file");
        if (file.size > 4194304) throw Error("CSV must fit within 4 MiB");
        orbit = await api("trajectory", { csv: await file.text() });
      }
      await setObj("satellites", id || newId("sat"), {
        name: f.get("name").trim(),
        orbit,
      });
    },
  );
}
function earthSettings() {
  modal(
    "Earth orientation",
    '<p>Pin final, observed or predicted IERS data for this scenario interval. The selected daily values travel with the scenario.</p><label class="field">Local finals2000A file (optional)<input name="file" type="file"></label><p>Leave the file empty to use the installed IERS A bulletin.</p>',
    "Preview data",
    async (f) => {
      const file = f.get("file");
      let raw = null;
      if (file?.size) {
        if (file.size > 5700000) throw Error("Bulletin exceeds 5.7 MB");
        raw = await new Promise((resolve, reject) => {
          const r = new FileReader();
          r.onload = () => resolve(r.result.split(",")[1]);
          r.onerror = reject;
          r.readAsDataURL(file);
        });
      }
      const eop = await api("eop", { interval: doc.interval, file: raw });
      const states = [...new Set(eop.days.map((d) => d.status))].join(", ");
      modal(
        "Review Earth orientation",
        "<p>" +
          esc(states) +
          " · " +
          eop.days.length +
          " daily records</p><p>File SHA-256 <code>" +
          esc(eop.file_sha256) +
          "</code></p>",
        "Use in scenario",
        () =>
          apply(
            { ...doc, scenario_version: "2", earth_orientation: eop },
            selected,
          ),
      );
    },
  );
}
function edit(group, id, parent, show = modal) {
  const old = id ? doc[group][id] : null,
    key =
      id ||
      newId(
        {
          facilities: "site",
          satellites: "sat",
          sensors: "sensor",
          analyses: "analysis",
        }[group],
      );
  const fn = (value) => setObj(group, key, value);
  if (group === "facilities") facilityForm(old, fn, placeFacility, show);
  if (group === "satellites") {
    if (old?.orbit.record)
      modal(
        "Edit catalog satellite",
        '<label class="field">Name<input required maxlength="150" name="name" value="' +
          esc(old.name) +
          '"></label>',
        "Apply changes",
        (f) => fn({ ...old, name: f.get("name").trim() }),
      );
    else if (old?.orbit.line1) sourceOrbit(id, "tle");
    else if (old?.orbit.rows) sourceOrbit(id, "csv");
    else satelliteForm(old, doc.interval, fn, show);
  }
  if (group === "sensors") {
    parent = old?.platform || parent;
    sensorForm(
      old,
      parent,
      !!doc.facilities[parent],
      fn,
      doc.engineering ? Object.fromEntries(Object.entries({...doc.facilities,...doc.satellites}).filter(([k])=>k!==parent)) : doc.facilities[parent] ? doc.satellites : doc.facilities,
      show,
    );
  }
  if (group === "analyses") analysisForm(old, doc, fn, parent, show);
}
function remove(id) {
  const d = normalize(copy(doc)),
    group = kind(id),
    gone = new Set([id]);
  for (const [k, s] of Object.entries(d.sensors))
    if (s.platform === id || s.target === id) gone.add(k);
  for (const [k, s] of Object.entries(d.sources || {}))
    if (s.parent === id && s.file.startsWith("https://ceos-capabilities.org/"))
      gone.add(k);
  const affected = Object.entries(d.analyses).filter(([, a]) =>
    [...a.sensors, ...a.targets].some((k) => gone.has(k)),
  );
  const childNames = [...gone]
    .filter((k) => k !== id)
    .map((k) => (d.sensors[k] || d.sources[k]).name);
  const text = [
    childNames.length ? "Sensors to remove: " + childNames.join(", ") : "",
    affected.length
      ? "Analyses whose selections will change: " +
        affected.map(([, a]) => a.name).join(", ")
      : "",
  ].filter(Boolean);
  modal(
    "Delete " + names[group].toLowerCase() + "?",
    "<p>" +
      esc(item(id).name) +
      "</p>" +
      text.map((line) => '<p class="info">' + esc(line) + "</p>").join(""),
    "Delete",
    async () => {
      delete d[group][id];
      if(d.engineering){
        for(const key of gone){
          delete d.engineering.sensors[key];
          delete d.engineering.platforms[key];
        }
        for(const request of Object.values(d.engineering.requests||{})){
          if([request.sensor,request.target,request.transfer_via,request.receiver].some(k=>gone.has(k)))
            throw Error("Remove associated planner requests first.");
        }
      }
      for (const k of gone) delete d.sensors[k];
      for (const k of gone)
        if (d.sources?.[k]?.kind==="Equipment" || d.sources?.[k]?.file.startsWith("https://ceos-capabilities.org/"))
          delete d.sources[k];
      for (const [, a] of affected) {
        a.sensors = a.sensors.filter((k) => !gone.has(k));
        a.targets = a.targets.filter((k) => !gone.has(k));
      }
      await apply(d, null);
    },
  );
}
function activate(id) {
  if (active === id) return;
  active = id;
  checked = null;
  report = null;
  failure = "";
  panel.reset();$("review-run").hidden=true;
}
function select(id, observed = null) {
  if (pending) return notify("Apply or revert your changes in Properties first.");
  if (doc.analyses[id] && active !== id) {
    if (running) return notify("Wait for the active run to finish.");
    activate(id);
    checkAnalysis();
  }
  cancelPlace();
  selected = id;
  if(compact.matches)showPane(observed?"map":"properties");
  pairTarget = observed;
  inspector();
  explorer();
  updateToolbar();
  drawTime();
}
const navigatorPane = scenarioTree({
  choose: select,
  actions: objectActions,
  rename: renameObject,
  inventory: () => inventory(doc, apply, placeFacility),
  canNavigate:()=>!pending || (notify("Apply or revert changes in Properties first."),false),
  include:ids=>{
    if(pending||running) return notify("Finish the current edit or run first.");
    const id=active, draft=copy(doc.analyses[id]);
    draft.sensors=[...new Set([...draft.sensors,...ids])];
    analysisForm(draft,doc,value=>setObj("analyses",id,value));
  }
});

function explorer() {
  navigatorPane.update(doc,selected,active,checked?.pairs,missionOrigin?.study.analysis===active?missionOrigin.study.models:[]);
}

function renameObject(id) {
  if (pending || running) return notify("Finish the current edit or run first.");
  const obj=item(id), group=kind(id);
  modal("Rename "+names[group].toLowerCase(),
    '<label class="field">Name<input required name="name" maxlength="150" value="'+esc(obj.name)+'"></label>',
    "Rename", async form => {
      const name=form.get("name").trim();
      if (!name) throw Error("Enter a name.");
      if (name!==obj.name) await setObj(group,id,{...obj,name});
    }, root=>root.elements.name.select());
}

function objectActions(id) {
  if (pending || running) return notify("Finish the current edit or run first.");
  const obj=item(id), group=kind(id);
  const sensor=group==="sensors", analysis=group==="analyses";
  const host=sensor ? obj.platform : id;
  const mobile=doc.engineering?.platforms?.[id]?.route?.length;
  const entries = [];
  if (analysis) {
    entries.push(["Configure analysis","Review observing sensors, targets and timing.",()=>edit(group,id)]);
    if (id!==active) entries.push(["Make active","Select this analysis for the next run.",()=>select(id)]);
    entries.push(["Copy analysis","Create an independent configuration for a trade study.",()=>{
      const clone=copy(obj);
      clone.name=(obj.name.slice(0,145)+" copy");
      analysisForm(clone,doc,value=>setObj("analyses",newId("analysis"),value));
      $("dialog-heading").textContent="Copy analysis";
      $("submit").textContent="Create copy";
    }]);
  } else {
    entries.push(["Locate on map","Center the view at the current playback time.",()=>{
      select(id);
      if (!locate(host)) notify("Position unavailable. Wait for the trajectory to load.");
    }]);
    if (sensor) {
      entries.push(["Go to platform",item(host).name,()=>navigatorPane.reveal(host)],
        ["Create analysis","Start with this observing sensor.",()=>edit("analyses",null,id)],
        ["Copy sensor","Choose a platform for the copy.",()=>duplicate(doc,id,apply)]);
    } else entries.push(["Add sensor","Attach a new instrument to this platform.",()=>edit("sensors",null,id)]);
    if (active) {
      const a=doc.analyses[active], field=sensor?"sensors":"targets";
      const included=a[field].includes(id), role=sensor?"sensor":"target";
      entries.push([(included?"Remove ":"Include ")+role+(included?" from":" in")+" active analysis",
        a.name+" · Review the selection before applying.",()=>{
          const draft=copy(a);
          draft[field]=included?a[field].filter(k=>k!==id):[...a[field],id];
          analysisForm(draft,doc,value=>setObj("analyses",active,value));
        }]);
    }
    entries.push(["Engineering","Inspect advanced settings.",()=>advanced(doc,id,apply)]);
    if (mobile) entries.push(["Edit trajectory","Change the route or timing.",()=>routeEditor(doc,id,api,apply,placeFacility)]);
  }
  entries.push(["Rename","Keep the same object ID and references.",()=>renameObject(id)]);
  if (!analysis) {
    for (const [key,a] of Object.entries(doc.analyses)) {
      if (a.targets.includes(id)||a.sensors.some(k=>k===id||doc.sensors[k]?.platform===id)) {
        entries.push(["Go to analysis",a.name,()=>navigatorPane.reveal(key)]);
      }
    }
  }
  entries.push(["Delete","Review affected objects before deleting.",()=>remove(id)]);
  menu(obj.name,entries);
}

$("add-sensor").onclick = () => {
  const host=doc.sensors[selected]?.platform || selected;
  if (doc.facilities[host]||doc.satellites[host]) return edit("sensors",null,host);
  const platforms=Object.entries({...doc.facilities,...doc.satellites});
  if (!platforms.length) return notify("Add a platform first.");
  menu("Choose a platform",platforms.map(([id,obj])=>[obj.name,id,()=>edit("sensors",null,id)]));
};
function properties(list) {
  return (
    '<dl class="props">' +
    list
      .map(
        ([a, b]) => "<div><dt>" + esc(a) + "</dt><dd>" + esc(b) + "</dd></div>",
      )
      .join("") +
    "</dl>"
  );
}
function inspector() {
  document.querySelector(".inspector").scrollTop = 0;
  const wrap = $("details"),
    k = kind(selected);
  if (!k) {
    wrap.innerHTML =
      "<h3>Scenario overview</h3>" +
      properties([
        ["Facilities", Object.keys(doc.facilities).length],
        ["Satellites", Object.keys(doc.satellites).length],
        ["Sensors", Object.keys(doc.sensors).length],
        ["Analyses", Object.keys(doc.analyses).length],
      ]) +
      '<p class="info">' +
      (!Object.keys(doc.facilities).length
        ? "Add a ground site using the Platform button."
        : !Object.keys(doc.satellites).length
          ? "Add a satellite to study observations from or to this site."
          : !Object.keys(doc.sensors).length
            ? "Select a platform and choose Add sensor."
            : !Object.keys(doc.analyses).length
              ? "Choose Analysis to select an observing sensor and an observed object."
              : "Choose Run analysis to inspect the observation windows.") +
      "</p>";
    return;
  }
  const direct = !(k === "satellites" && (item(selected).orbit.record ||
    item(selected).orbit.rows || item(selected).orbit.line1));
  const obj = item(selected),
    list = [];
  if (k === "satellites" && obj.orbit.record)
    list.push(
      ["Trajectory", obj.orbit.source + " · SGP4 · TEME"],
      ["NORAD ID", obj.orbit.record.NORAD_CAT_ID],
      ["Epoch (UTC)", obj.orbit.record.EPOCH],
      ["Retrieved", obj.orbit.retrieved],
    );
  else if (k === "satellites" && obj.orbit.line1)
    list.push(
      ["Trajectory", "SGP4 · TEME"],
      ["Catalog number", obj.orbit.line1.slice(2, 7)],
      ["TLE epoch (YYDDD UTC)", obj.orbit.line1.slice(18, 32)],
    );
  else if (k === "satellites" && obj.orbit.rows)
    list.push(
      ["Trajectory", "GCRS · linear Cartesian ephemeris"],
      ["Samples", obj.orbit.rows.length],
      ["Epoch", obj.orbit.epoch],
    );
  if (k === "sensors") list.push(["Platform", item(obj.platform).name]);
  if (k !== "analyses") {
    const uses = Object.values(doc.analyses).filter(a => a.targets.includes(selected) ||
      a.sensors.some(id => id === selected || doc.sensors[id]?.platform === selected));
    list.push(["Used by", uses.map(a => a.name).join(", ") || "No analyses"]);
  }
  wrap.innerHTML =
    '<span class="kind">' +
    (k === "facilities" ? esc(doc.engineering?.platforms?.[selected]?.kind || obj.role || "Facility") : names[k]) +
    "</span><h3>" +
    esc(obj.name) +
    "</h3>" +
    '<div class="buttons">' +
    (k === "sensors"
      ? '<button class="primary" id="observe">Create analysis</button>'
      : "") +
    (["facilities", "satellites"].includes(k)
      ? '<button class="primary" id="attach">＋ Add sensor</button>'
      : "") +
    (k==="analyses" ? "" : '<button id="advanced">Engineering</button>') +
    (k==="sensors" ? '<button id="duplicate">Copy sensor</button>' : "") +
    (doc.engineering?.platforms?.[selected]?.route?.length ? '<button id="route">Edit trajectory</button>' : "") +
    (direct ? "" : '<button id="edit">Edit satellite</button>') +
    '<button class="danger" id="delete">Delete</button></div>' +
    (direct ? '<form id="properties"></form>' : "") +
    properties(list) +
    (k === "sensors"
      ? '<p class="info">The sensor outline shows angular width. A satellite footprint follows the visible WGS 84 surface.</p>'
      : "");
  if (k === "satellites" && (obj.orbit.record || obj.orbit.line1)) {
    // A fresh element per inspection keeps late responses out of the next selection.
    const note = document.createElement("p");
    note.className = "info";
    note.textContent = "Checking element epoch…";
    wrap.insertBefore(note, wrap.querySelector(".buttons"));
    api("orbit-evidence", {
      satellite: { name: obj.name, orbit: obj.orbit },
      interval: doc.interval,
    })
      .then((orbit) => {
        note.textContent =
          "Scenario minus epoch (days) " +
          orbit.start_offset_days.toFixed(3) + " to " +
          orbit.end_offset_days.toFixed(3) + " · " + orbit.limits;
      })
      .catch((error) => {
        note.className = "warn";
        note.textContent = "Epoch check unavailable. " + error.message;
      });
  }
  if (direct) {
    edit(k, selected, null, propertiesForm((changed) => {
      pending = changed;
      updateToolbar();
    }, () => {
      pending = false;
      cancelPlace();
      inspector();
      updateToolbar();
    }));
  } else $("edit").onclick = () => edit(k, selected);
  const detector=doc.engineering?.sensors?.[selected]?.optics;
  if(detector&&$("properties")){
    const fields=$("properties").elements;
    const angle=n=>Math.atan(n*detector.pixel_um/2000/detector.focal_mm)*180/Math.PI;
    const note=document.createElement("p");
    note.className="info";
    note.textContent="Detector field of view · "+[detector.width_px,detector.height_px].map(n=>(2*angle(n)).toFixed(3)+"°").join(" × ")+". Change the detector in Engineering. Clearing it restores manual angles.";
    fields.pattern.parentElement.before(note);
    for(const k of ["pattern","half_angle_deg","vertical_half_angle_deg"])fields[k].parentElement.hidden=true;
  }
  if($("advanced"))$("advanced").onclick=()=>advanced(doc,selected,apply);
  if($("route"))$("route").onclick=()=>routeEditor(doc,selected,api,apply,placeFacility);
  if($("duplicate"))$("duplicate").onclick=()=>duplicate(doc,selected,apply);
  if(doc.engineering?.platforms?.[selected]?.route?.length){
    $("properties")?.remove();
    const message=document.createElement("p");
    message.textContent="Position follows the saved UTC trajectory. Use Edit trajectory to change it.";
    wrap.append(message);
  }
  $("delete").onclick = () => remove(selected);
  if ($("attach")) $("attach").onclick = () => edit("sensors", null, selected);
  if ($("observe"))
    $("observe").onclick = () => edit("analyses", null, selected);
}
function drawTime() {
  const t0 = Date.parse(doc.interval.start),
    t1 = Date.parse(doc.interval.end);
  $("clock").textContent =
    new Date(t0 + (t1 - t0) * time)
      .toISOString()
      .replace("T", " ")
      .slice(0, 23) + " UTC";
  $("time").value = Math.round(time * 1000);
  mapUpdate(doc, paths, selected, time, pairTarget);
  panel.clock(t0 + (t1 - t0) * time);
}
const pendingScenes=new Set();
let stopping=false;
function refreshScene() {
  if(stopping)return;
  const key = JSON.stringify([
    doc.interval,
    doc.earth_orientation,doc.engineering?.platforms,
    Object.entries(doc.satellites).map(([id, s]) => [id, s.orbit]),
  ]);
  if (key === pathKey) return;
  pathKey = key;
  const gen = ++sceneGeneration;
  paths = {};
  drawTime();
  if (!Object.keys(doc.satellites).length && !Object.values(doc.engineering?.platforms||{}).some(p=>p.route?.length)) {
    $("map-status").textContent = "";
    return;
  }
  $("map-status").textContent = "Calculating paths…";
  const scene=api("scene", { scenario: doc })
    .then((result) => {
      if (gen !== sceneGeneration) return;
      paths = result;
      $("map-status").textContent = "";
      drawTime();
    })
    .catch((e) => {
      if (gen === sceneGeneration) $("map-status").textContent = e.message;
    });
  pendingScenes.add(scene);
  scene.finally(()=>pendingScenes.delete(scene));
}
function relevant(d, id) {
  const a = d.analyses[id];
  if (!a) return "";
  const sensors = a.sensors.map((k) => d.sensors[k]),
    platforms = new Set([
      ...a.targets,
      ...sensors.filter(Boolean).map((s) => s.platform),
    ]);
  return JSON.stringify([
    d.model_version, d.engineering,
    d.earth_orientation ?? null,
    a.interval || d.interval,
    a,
    sensors,
    [...platforms].map((k) => d.facilities[k] || d.satellites[k]),
  ]);
}
function stale() {
  return !!report && relevant(doc, active) !== runInputs;
}
function updateToolbar() {
  $("scenario-title").textContent = doc.name;
  $("save-state").textContent = pending ? "Unapplied changes" : dirty() ? "Unsaved changes" : "Saved";
  $("undo").disabled = pending || !undoStack.length;
  $("redo").disabled = pending || !redoStack.length;
  $("save").disabled = pending;
  $("show-properties").disabled = pending;
  for (const id of ["add-platform","add-sensor","add-analysis"]) $(id).disabled=pending||running;
  $("configure").disabled = !active || pending;
  const selector = $("active-analysis");
  $("detail").disabled=running;
  selector.disabled = running || pending || !active;
  selector.innerHTML = active ? Object.entries(doc.analyses).map(([id, a]) =>
    `<option value="${esc(id)}">${esc(a.name)}</option>`).join("") : "<option>No analysis</option>";
  if (active) selector.value = active;
  $("result-actions").hidden = running;
  const button = $("run");
  button.disabled = running || pending || !checked?.ready;
  button.textContent = running ? "Running…" : "Run analysis";
  const state = $("run-state");
  state.textContent = pending ? "Apply or revert properties" : running ? "Calculating…" :
    failure ? (/cancelled/i.test(failure)?"Cancelled":"Run failed") : !active ? "Add an analysis" : checked?.error ? "Review setup" :
    stale() ? "Inputs changed. Rerun to update." : !checked?.ready ? "Checking…" : report ? "Up to date" : "Ready";
  state.classList.toggle("warn", !!(pending || failure || stale() || checked?.error));
}
async function checkAnalysis() {
  const generation = ++checkGeneration;
  const box = $("preflight"), analysis = doc.analyses[active];
  checked = null;
  failure = "";
  if (!analysis) {
    box.innerHTML = "<summary>Setup · Choose platforms, attach a sensor and add an analysis</summary>";
    return;
  }
  const a = analysis.settings;
  box.innerHTML = "<summary>Checking analysis setup…</summary>";
  try {
    const data = await api("preflight", {scenario: doc, analysis: active,detail:$("detail").value});
    if (generation !== checkGeneration) return;
    const { pairs, interval, duration_s, estimated, limit, excluded } = data;
    const fmt = n => n.toLocaleString("en-US");
    const list = pairs.map(([sensor, target]) =>
      esc(item(sensor).name) + " → " + esc(item(target).name));
    const valid = new Set(pairs.map(pair => JSON.stringify(pair)));
    const skipped = [];
    for (const sensor of analysis.sensors) {
      for (const target of analysis.targets) {
        if (skipped.length === 30) break;
        if (!valid.has(JSON.stringify([sensor, target])))
          skipped.push(esc(item(sensor).name) + " → " + esc(item(target).name));
      }
    }
    box.innerHTML = `<summary><b>Setup</b> · ${pairs.length} ${pairs.length===1?"pair":"pairs"} · ${esc(interval.start)} – ${esc(interval.end)} · Model ${esc(doc.model_version)} · Sample ${a.sample_step_s} s · Search ${a.search_step_s} s · Tolerance ${a.tolerance_s} s · ${fmt(estimated)} / ${fmt(limit)} evaluations (est.)</summary>
      <div><p>${analysis.interval ? "Analysis" : "Scenario"} interval · ${duration_s} s · UTC</p>
      <p>${data.detail==="summary"?"Summary keeps windows, coverage and engineering results. Choose Full for sample, state and relative geometry tables.":"Full · "+fmt(data.retained_samples)+" samples · about "+(data.estimated_sample_bytes/1048576).toFixed(1)+" MiB of sample data"}</p>
      <p><b>Observing sensor → target</b> · ${list.join(" · ")}</p>
      <p>${excluded} excluded (same platform type or different tracking target) · ${skipped.join(" · ")}${excluded > skipped.length ? " …" : ""}</p>
      <p>Tracking pairs are independent. ${doc.model_version !== "1" ? "Sample times also contribute to event detection." : "Samples and event searches use separate grids."} Short events can be missed.</p></div>`;
    checked = {ready: true,pairs};
    navigatorPane.setPairs(pairs);
  } catch (e) {
    if (generation !== checkGeneration) return;
    checked = {error: e.message};
    box.innerHTML = '<summary class="warn">Setup blocked · ' + esc(e.message) + '</summary>';
  }
  updateToolbar();
}
async function run() {
  if (!active || pending || running || !checked?.ready) return;
  const current = session, id = active, inputs = relevant(doc, active);
  running = true;
  failure = "";
  $("preflight").open = false;
  updateToolbar();
  try {
    const next = await api("run", {scenario: doc, analysis: id, capture: true});
    if (current !== session || active !== id) return;
    if (inputs !== relevant(doc,id)) return;
    report = next.report;
    runInputs = inputs;
    panel.show(report, next.id, null, stale());
    const windows=Object.values(report.result.steps).reduce((n,x)=>n+x.output.windows.length,0);
    $("review-run").hidden=false;
    $("review-run").textContent=$("result-tabs").querySelector('[aria-pressed=true]')?.textContent==="Compare"?"Review comparison":"View "+windows+" windows";
    showPane("results");
    if(!$("mission").open)missionUI.stage($("review-run").textContent==="Review comparison"?"Compare":"Results",doc.name);
    drawTime();
  } catch (e) {
    if (current !== session || active !== id) return;
    failure = e.message;
    panel.failed(failure);
  } finally {
    if (current === session) {
      running = false;
      updateToolbar();
    }
  }
}
function inspectEvent(utc, sensor, target) {
  if (pending || stale()) return notify("Apply or revert changes and run again to inspect results.");
  restoreWorkspace();
  stop();
  const start = Date.parse(doc.interval.start);
  time = (Date.parse(utc) - start) / (Date.parse(doc.interval.end) - start);
  select(sensor || target, sensor ? target : null);
  showPane("map");
  return true;
}
function render() {
  if (!doc.analyses[active]) activate(Object.keys(doc.analyses)[0] || null);
  checkAnalysis();
  updateToolbar();
  explorer();
  inspector();
  refreshScene();
  panel.markStale(stale());
  drawTime();
}
$("run").onclick = safe(run);
$("planner").onclick=()=>{
  if(!active)return notify("Create an analysis first.");
  planner(doc,active,api,apply,(utc,sensor,target)=>{
    restoreWorkspace();stop();
    time=(Date.parse(utc)-Date.parse(doc.interval.start))/(Date.parse(doc.interval.end)-Date.parse(doc.interval.start));
    select(sensor,target);
  },download);
};
$("variants").onclick=()=>{
  if(!active)return notify("Create an analysis first.");
  variants(doc,active,api,apply,download);
};
$("configure").onclick = () => {
  restoreWorkspace();
  if ($("editor").classList.contains("hide-properties")) edit("analyses", active);
  else select(active);
};
$("active-analysis").onchange = (e) => select(e.target.value);
$("undo").onclick = () => historyMove(true);
$("redo").onclick = () => historyMove(false);
document.addEventListener("click", (e) => {
  if (!doc) return;
  if (!e.target.closest("#preflight")) $("preflight").open = false;
  if (!pending || e.target.closest("#properties, #dialog, .viewport, #result-tabs, #result-body, #expand, #view-button, #view-options, #search")) return;
  e.preventDefault();
  e.stopPropagation();
  notify("Apply or revert your changes in Properties first.");
}, true);
$("new").onclick = () => {
  const blank = {
    scenario_version: "2",
    model_version: "1",
    name: "Untitled scenario",
    interval: { start: "2025-01-01T00:00:00Z", end: "2025-01-01T03:00:00Z" },
    facilities: {},
    satellites: {},
    sensors: {},
    analyses: {},
  };
  scenarioForm(
    blank,
    async (v) => {
      Object.assign(blank, v);
      await api("validate", { scenario: blank });
      openDoc(blank);
    },
    true,
  );
};
let missionExample=null,missionOrigin=null;
const missionUI=missionWorkspace(api,download,
  (d,analysis,key,origin)=>guard(()=>{openDoc(d,null,null,analysis,!!origin);missionExample=key;missionOrigin=origin;$("return-study").hidden=!origin?.returnToStudy;if(origin?.selected&&kind(origin.selected))select(origin.selected);else explorer()}),
  (r,utc,sensor,target)=>guard(()=>{
    openDoc(r.scenario,null,null,r.analysis_id,true);
    report=r;runInputs=relevant(r.scenario,r.analysis_id);
    panel.show(r,null,"Mission snapshot",false);
    updateToolbar();inspectEvent(utc,sensor,target);drawTime();
  }),()=>doc,(stage)=>{
    if(!report||!["Results","Compare"].includes(stage))return false;
    showPane("results");panel.choose(stage==="Compare"?"Compare":"Overview");
    return true;
  });
$("return-study").onclick=safe(async()=>{
  if(pending)return notify("Apply or revert edits before returning.");
  if(!missionOrigin?.returnToStudy)return;
  const origin=missionOrigin;
  const returned=JSON.stringify(doc);
  const stored=await origin.returnToStudy(structuredClone(doc),selected);
  if(stored&&origin===missionOrigin&&JSON.stringify(doc)===returned){
    saved=returned;
    $("save-state").textContent="Study working copy";
  }
  if(origin===missionOrigin){missionOrigin=null;$("return-study").hidden=true}
});
$("mission-history").onclick=safe(missionUI.history);
$("mission-view").onclick=safe(missionUI.results);
$("mission-open").onclick=safe(()=>{
 if(missionOrigin?.returnToStudy)return $("return-study").click();
 if(pending)return notify("Apply or revert edits before creating a study.");
 return missionUI.current(structuredClone(doc),active,missionExample,missionOrigin);
});
$("browse").onclick = safe(() => browse(api, study => {
  openDoc(structuredClone(study.base),null,null,study.analysis);
  $("detail").value=study.plan.detail;
  checkAnalysis();
  missionExample=study.id;
  $("guide").hidden=false;
  $("guide").onclick=()=>guide(study,doc,apply);
  notify("Run and pin a baseline. Open Study guide to preview the variation.");
},missionUI.example));
$("example").onclick = safe(async () =>
  openDoc(await api("example"), null, null, "opportunities"),
);
$("home").onclick = () => {
  if($("mission").open){$("stage-home").click();return}
  if (doc) guard(safe(library));
};
$("brand").onclick = (e) => {
  e.preventDefault();
  $("home").click();
};
$("scenario-edit").onclick = () =>
  scenarioForm(doc, (v) => apply({ ...(Number(v.model_version)>=3?upgrade(doc):doc), ...v,...(v.model_version==="4"?{scenario_version:"4"}:{}) }, selected), false);
$("equipment-open").onclick=safe(()=>equipment(api));
$("add-platform").onclick = () =>
  menu("Add platform", [
    ["Equipment library", "Review equipment and add it to this scenario.", safe(()=>{
      const before=doc;
      return equipment(api,{doc,id:selected,analysis:active,apply:(d,id)=>{
        if(doc!==before||pending)throw Error("Scenario changed. Reopen the library.");
        return apply(d,id);
      }});
    })],
    ...(doc.sensors[selected]||doc.satellites[selected]||doc.facilities[selected]?[["Save to library", "Save the selected object for reuse.",safe(()=>equipment(api,{doc,id:selected,publish:true}))]]:[]),
    ...["aircraft","vessel","vehicle"].map((kind,i)=>[["Aircraft","Maritime vessel","Ground vehicle"][i],"Edit UTC waypoints or generate a route.",()=>routeEditor(doc,newId("mobile"),api,apply,placeFacility,kind)]),
    ["Platform presets","Start with a synthetic spacecraft, station or point target.",safe(async()=>presets(await api("example"),doc,apply))],
    [
      "Add from catalog",
      "Search CelesTrak satellites and CEOS instruments.",
      () => {
        const before = doc;
        catalogForm(before, api, async (next) => {
          if (doc !== before)
            throw Error("Scenario changed. Open the catalog again.");
          await apply(
            next,
            Object.keys(next.satellites).find(
              (id) => !Object.hasOwn(before.satellites, id),
            ) || selected,
          );
        });
      },
    ],
    [
      "Ground facility",
      "Place a site on Earth or enter its coordinates.",
      () => edit("facilities"),
    ],
    [
      "Satellite",
      "Start from an editable design orbit.",
      () => edit("satellites"),
    ],
    [
      "Satellite constellation",
      "Build a Walker Delta or Star layout across orbital planes.",
      buildConstellation,
    ],
    [
      "Satellite from TLE",
      "Paste two orbital element lines.",
      () => sourceOrbit(null, "tle"),
    ],
    [
      "Satellite from CSV",
      "Load timestamped GCRS position and velocity.",
      () => sourceOrbit(null, "csv"),
    ],
  ]);
$("add-analysis").onclick = () => edit("analyses");
$("save").onclick = safe(() => store());
function openSnapshot(r, id, name) {
  if (pending) return notify("Apply or revert changes first.");
  guard(() => {
    openDoc(r.scenario, null, null, r.analysis_id);
    report = r;
    runInputs = relevant(r.scenario, r.analysis_id);
    panel.show(r, id, name, false);
    updateToolbar();
    drawTime();
  });
}
function browseRuns() {
  return savedRuns(api, openSnapshot);
}
$("saved-runs").onclick = safe(browseRuns);
$("import-stk").onclick = () =>
  importStudy(api, null, async (d) => {
    openDoc(d);
    await autosave(doc);
  });
$("file-menu").onclick = () =>
  menu("Scenario file", [
    ...(undoStack.length
      ? [["Undo", "Restore the previous edit.", () => historyMove(true)]]
      : []),
    ...(redoStack.length
      ? [["Redo", "Reapply the next edit.", () => historyMove(false)]]
      : []),
    [
      "Import STK",
      "Preview files and add objects to this scenario.",
      () => importStudy(api, doc, (d) => apply(d, null)),
    ],
    [
      "Earth orientation",
      "Inspect and pin an installed bulletin or local update.",
      earthSettings,
    ],
    [
      "Saved runs",
      "Open a named run or compare two studies.",
      safe(browseRuns),
    ],
    ["Save As", "Save a separate copy in the library.", saveAs],
    [
      "Export scenario",
      "Download a portable .scenario.yaml file.",
      safe(async () =>
        download(
          doc.name.replace(/[^\w-]+/g, "-") + ".scenario.yaml",
          (await api("export", { scenario: doc })).text,
          "application/yaml",
        ),
      ),
    ],
    ["Open library", "Browse or import scenarios.", () => guard(safe(library))],
    [
      "Stop Studio",
      "Close the local server.",
      () =>
        modal(
          "Stop Studio?",
          "<p>Save your scenario before stopping. Your saved library and recovered drafts stay on this computer.</p>",
          "Stop server",
          async () => {
            stopping=true;
            try{
              await Promise.allSettled([...pendingScenes]);
              await api("stop", {});
            }catch(err){stopping=false;throw err}
            // Let the dialog finish submitting and pending renders finish safely.
            stop();
            clearTimeout(noticeTimer);
            ++session;
            ++sceneGeneration;
            ++checkGeneration;
            doc = null;
            document.querySelector("header.top").hidden = true;
            $("library").hidden = true;
            $("editor").hidden = true;
            $("notice").hidden = true;
            $("stopped").hidden = false;
          },
        ),
    ],
  ]);
$("import").onclick = () => $("upload").click();
$("upload").onchange = safe(async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  if (file.size > 4194304)
    throw Error("Scenario files must be 4 MiB or smaller");
  openDoc(await api("import", { text: await file.text() }));
});
$("time").oninput = (e) => {
  time = Number(e.target.value) / 1000;
  drawTime();
};
$("play").onclick = () => {
  if (playing) {
    stop();
    return;
  }
  if (time >= 1) time = 0;
  $("play").textContent = "Ⅱ";
  $("play").setAttribute("aria-label", "Pause scenario");
  playing = setInterval(() => {
    time = Math.min(1, time + 0.002);
    drawTime();
    if (time >= 1) stop();
  }, 100);
};
window.addEventListener("beforeunload", (e) => {
  if (pending || dirty()) {
    e.preventDefault();
    e.returnValue = "";
  }
});
window.addEventListener("keydown", (e) => {
  if ($("mission").open) return;
  if (pending && (e.ctrlKey || e.metaKey) && e.key === "s") {
    e.preventDefault();
    notify("Apply or revert your changes in Properties first.");
    return;
  }
  if (pending || (e.target.matches("input,textarea,select") && e.key === "z")) return;
  if (
    (e.ctrlKey || e.metaKey) &&
    e.key.toLowerCase() === "z" &&
    doc &&
    !$("dialog").open
  ) {
    e.preventDefault();
    historyMove(!e.shiftKey);
    return;
  }
  if ((e.ctrlKey || e.metaKey) && e.key === "s" && doc && !$("dialog").open) {
    e.preventDefault();
    safe(() => store())();
  }
});
initMap(select, api);
safe(library)();
