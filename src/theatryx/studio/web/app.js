import {
  $,
  esc,
  modal,
  menu,
  scenarioForm,
  facilityForm,
  satelliteForm,
  constellationForm,
  constellationGroups,
  sensorForm,
  analysisForm,
} from "./forms.js";
import {
  initMap,
  update as mapUpdate,
  placeFacility,
  cancelPlace,
} from "./map.js";
import { importStudy, inventory } from "./import.js";
import { catalogForm } from "./catalog.js";
import { savedRuns, coverageHtml, runActions, nextWindows } from "./runs.js";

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
const symbols = {
  facilities: "⌂",
  satellites: "◇",
  sensors: "◉",
  analyses: "▥",
};
const copy = (o) => structuredClone(o);
let capturedRun = null;
let undoStack = [],
  redoStack = [],
  draftId = null,
  sequence = 0,
  savedRun = null;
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
async function api(path, body) {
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
function openDoc(d, id = null, rev = null, initial = null) {
  $("notice").hidden = true;
  stop();
  cancelPlace();
  ++session;
  undoStack = [];
  redoStack = [];
  draftId = crypto.randomUUID();
  sequence = 0;
  savedRun = null;
  running = false;
  doc = normalize(d);
  libraryId = id;
  revision = rev;
  saved = id ? JSON.stringify(doc) : "";
  selected = initial;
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
  running = false;
  report = null;
  saved = "";
  $("save-state").textContent = "";
  $("file-actions").hidden = true;
  $("editor").hidden = true;
  // Clear the previous list before showing the library, even on a slow refresh.
  $("saved-list").replaceChildren();
  $("drafts").hidden = true;
  $("library").hidden = false;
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
  render();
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
  d.scenario_version = "2";
  const current = session;
  await api("validate", { scenario: d });
  if (current !== session) return;
  undoStack.push(doc);
  if (undoStack.length > 40) undoStack.shift();
  redoStack = [];
  doc = normalize(d);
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
function edit(group, id, parent) {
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
  if (group === "facilities") facilityForm(old, fn, placeFacility);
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
    else satelliteForm(old, doc.interval, fn);
  }
  if (group === "sensors") {
    parent = old?.platform || parent;
    sensorForm(
      old,
      parent,
      !!doc.facilities[parent],
      fn,
      doc.facilities[parent] ? doc.satellites : doc.facilities,
    );
  }
  if (group === "analyses") analysisForm(old, doc, fn, parent);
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
      for (const k of gone) delete d.sensors[k];
      for (const k of gone)
        if (d.sources?.[k]?.file.startsWith("https://ceos-capabilities.org/"))
          delete d.sources[k];
      for (const [, a] of affected) {
        a.sensors = a.sensors.filter((k) => !gone.has(k));
        a.targets = a.targets.filter((k) => !gone.has(k));
      }
      await apply(d, null);
    },
  );
}
function select(id, observed = null) {
  selected = id;
  pairTarget = observed;
  render();
}
function treeRow(k, id, child = false) {
  return `<button class="tree-row ${child ? "child" : ""}" data-select="${esc(id)}" aria-current="${selected === id}"><span class="symbol" aria-hidden="true">${symbols[k]}</span><span>${esc(doc[k][id].name)}</span></button>`;
}
function explorer() {
  let html = "";
  const expanded = new Set(
    Array.from(
      $("tree").querySelectorAll("details[open]"),
      (d) => d.dataset.constellation,
    ),
  );
  function platformRow(k, id) {
    let row = treeRow(k, id);
    for (const [sid, s] of Object.entries(doc.sensors))
      if (s.platform === id) row += treeRow("sensors", sid, true);
    return row;
  }
  for (const [k, title] of [
    ["facilities", "Ground sites"],
    ["satellites", "Satellites"],
    ["analyses", "Analyses"],
  ]) {
    html += '<span class="group-label">' + title + "</span>";
    for (const [id, obj] of Object.entries(doc[k])) {
      if (k === "satellites" && obj.constellation) continue;
      html += k === "analyses" ? treeRow(k, id) : platformRow(k, id);
    }
    if (k === "satellites") {
      for (const [name, members] of constellationGroups(doc)) {
        const open =
          expanded.has(name) ||
          members.includes(doc.sensors[selected]?.platform || selected);
        html += `<details class="fleet-tree" data-constellation="${esc(name)}" ${open ? "open" : ""}><summary>${esc(name)} (${members.length})</summary>${members.map((id) => platformRow(k, id)).join("")}</details>`;
      }
    }
    if (!Object.keys(doc[k]).length)
      html += '<span class="muted">None added</span>';
  }
  $("tree").innerHTML = html;
  if (Object.keys(doc.sources || {}).length) {
    const b = document.createElement("button");
    b.textContent =
      "Imported objects (" + Object.keys(doc.sources).length + ")";
    b.onclick = () => inventory(doc, apply, placeFacility);
    $("tree").prepend(b);
  }
  $("tree")
    .querySelectorAll("[data-select]")
    .forEach((b) => (b.onclick = () => select(b.dataset.select)));
}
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
              : "Select an analysis and choose Run analysis to inspect its observation windows.") +
      "</p>";
    return;
  }
  const obj = item(selected),
    list = [];
  if (k === "facilities")
    list.push(
      [
        "Latitude / longitude",
        obj.location.latitude_deg + "° / " + obj.location.longitude_deg + "°",
      ],
      ["Ellipsoidal height", obj.location.ellipsoid_height_m + " m"],
      ["Minimum elevation", obj.minimum_elevation_deg + "°"],
    );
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
  else if (k === "satellites")
    list.push(
      [
        "Orbit",
        obj.orbit.eccentricity === 0
          ? "Circular design orbit"
          : "Elliptical design orbit",
      ],
      ["Semimajor axis", obj.orbit.semimajor_axis_km.toLocaleString() + " km"],
      ["Inclination", obj.orbit.inclination_deg + "°"],
      ["Epoch", obj.orbit.epoch],
    );
  if (k === "sensors")
    list.push(
      ["Platform", item(obj.platform).name],
      [
        "Pointing",
        obj.mount.mode === "fixed" ? "Fixed direction" : "Ideal tracking",
      ],
      ["Field of view half-angle", obj.mount.half_angle_deg + "°"],
      ["Mount tilt", obj.mount.tilt_deg + "°"],
    );
  if (k === "sensors" && obj.mount.mode === "tracking")
    list.push(["Steering limit", obj.mount.steering_limit_deg + "°"]);
  if (k === "analyses") {
    const count = obj.sensors.flatMap((s) =>
      obj.targets.filter(
        (t) =>
          doc.sensors[s] &&
          (!doc.sensors[s].target || doc.sensors[s].target === t) &&
          (doc.facilities[t] || doc.satellites[t]) &&
          !!doc.facilities[doc.sensors[s].platform] !== !!doc.facilities[t],
      ),
    ).length;
    list.push(
      ["Compatible pairs", count],
      [
        "Interval",
        (obj.interval || doc.interval).start +
          " – " +
          (obj.interval || doc.interval).end,
      ],
      [
        "Search step / tolerance",
        obj.settings.search_step_s + " s / " + obj.settings.tolerance_s + " s",
      ],
    );
  }
  wrap.innerHTML =
    '<span class="kind">' +
    (k === "facilities" ? esc(obj.role || "Facility") : names[k]) +
    "</span><h3>" +
    esc(obj.name) +
    "</h3>" +
    properties(list) +
    '<div class="buttons">' +
    (k === "sensors"
      ? '<button class="primary" id="observe">Create analysis</button>'
      : "") +
    (["facilities", "satellites"].includes(k)
      ? '<button class="primary" id="attach">＋ Add sensor</button>'
      : "") +
    (k === "analyses"
      ? '<button class="primary" id="run" ' +
        (running ? "disabled" : "") +
        ">" +
        (running ? "Running…" : "Run analysis") +
        "</button>"
      : "") +
    '<button id="edit">Edit ' +
    names[k].toLowerCase() +
    '</button><button class="danger" id="delete">Delete</button></div>' +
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
  $("edit").onclick = () => edit(k, selected);
  $("delete").onclick = () => remove(selected);
  if ($("attach")) $("attach").onclick = () => edit("sensors", null, selected);
  if ($("run")) $("run").onclick = safe(() => run(selected));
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
      .slice(0, 19) + " UTC";
  $("time").value = Math.round(time * 1000);
  mapUpdate(doc, paths, selected, time, pairTarget);
  nextWindows(report, t0 + (t1 - t0) * time);
}
function refreshScene() {
  const key = JSON.stringify([
    doc.interval,
    doc.earth_orientation,
    Object.entries(doc.satellites).map(([id, s]) => [id, s.orbit]),
  ]);
  if (key === pathKey) return;
  pathKey = key;
  const gen = ++sceneGeneration;
  paths = {};
  drawTime();
  if (!Object.keys(doc.satellites).length) {
    $("map-status").textContent = "";
    return;
  }
  $("map-status").textContent = "Calculating orbit paths…";
  api("scene", { scenario: doc })
    .then((result) => {
      if (gen !== sceneGeneration) return;
      paths = result;
      $("map-status").textContent = "";
      drawTime();
    })
    .catch((e) => {
      if (gen === sceneGeneration) $("map-status").textContent = e.message;
    });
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
    d.model_version,
    d.earth_orientation ?? null,
    a.interval || d.interval,
    a,
    sensors,
    [...platforms].map((k) => d.facilities[k] || d.satellites[k]),
  ]);
}
async function run(id) {
  const current = session;
  running = true;
  inspector();
  results();
  try {
    const next = await api("run", {
      scenario: doc,
      analysis: id,
      capture: true,
    });
    if (current !== session) return;
    report = next.report;
    capturedRun = next.id;
    savedRun = null;
    results();
    $("results").scrollIntoView({ block: "nearest" });
  } finally {
    if (current === session) {
      running = false;
      inspector();
      results();
    }
  }
}
const stamp = (t) => t.replace("T", " ").replace(/(\.\d{3})\d*Z$/, "$1Z");
function results() {
  const box = $("results");
  box.hidden = !report;
  if (!report) return;
  const id = report.analysis_id,
    snap = report.scenario,
    a = snap.analyses[id],
    interval = a.interval || snap.interval;
  const stale = relevant(doc, id) !== relevant(snap, id);
  const t0 = Date.parse(interval.start),
    d = Date.parse(interval.end) - t0;
  let html =
    "<header><h2>" +
    esc(a.name) +
    '</h2><span class="grow"></span>' +
    runActions(savedRun) +
    '<button id="export-result">Export result JSON</button></header>';
  html += stale
    ? '<p class="warn">Inputs changed. Run the analysis again to update these results.</p>'
    : "";
  html +=
    '<p class="muted">Geometric opportunities · UTC · search ' +
    esc(a.settings.search_step_s) +
    " s · boundary tolerance " +
    esc(a.settings.tolerance_s) +
    " s. Shorter windows or gaps can be missed. Tracking pairs are independent.</p>";
  html += "<p>Observation model " + esc(report.scenario.model_version) + "</p>";
  for (const warning of report.warnings || [])
    html += '<p class="warn">' + esc(warning) + "</p>";
  for (const [key, orbit] of Object.entries(report.orbit_evidence || {})) {
    if (orbit.epoch_utc)
      html += '<p class="warn">' + esc(snap.satellites[key].name) +
        " · Analysis minus element epoch (days) " +
        orbit.start_offset_days.toFixed(3) + " to " + orbit.end_offset_days.toFixed(3) +
        " · Review orbit age and maneuvers.</p>";
  }
  if (report.coverage) html += coverageHtml(report, stale);
  const orientation = snap.earth_orientation;
  if (orientation)
    html +=
      "<p>Earth orientation · " +
      esc([...new Set(orientation.days.map((d) => d.status))].join(", ")) +
      " · IERS finals2000A</p>";
  for (const [key, pair] of Object.entries(report.pairs)) {
    const out = report.result.steps[key].output,
      label =
        snap.sensors[pair.sensor].name +
        " → " +
        (snap.facilities[pair.target] || snap.satellites[pair.target]).name;
    html +=
      '<article class="pair"><div class="pair-head"><h3>' +
      esc(label) +
      "</h3><small>" +
      out.windows.length +
      ' windows</small></div><div class="track">';
    for (const [i, w] of out.windows.entries()) {
      const start = (100 * (Date.parse(w.start) - t0)) / d,
        width = (100 * w.duration_s * 1000) / d;
      html += `<button ${stale ? "disabled" : ""} aria-label="Inspect window ${i + 1} for ${esc(label)}" data-pair="${key}" data-window="${i}" style="left:${start}%;width:${width}%"></button>`;
    }
    html += "</div>";
    if (out.windows.length) {
      html +=
        '<div class="table-wrap"><table><thead><tr><th>Entry (UTC)</th><th>Exit (UTC)</th><th>Duration</th></tr></thead><tbody>';
      for (const [i, w] of out.windows.entries())
        html += `<tr><td><button class="link" ${stale ? "disabled" : ""} data-pair="${key}" data-window="${i}">${stamp(w.start)}</button> ${w.clipped_start ? "(interval start)" : ""}</td><td>${stamp(w.end)} ${w.clipped_end ? "(interval end)" : ""}</td><td>${w.duration_s.toFixed(2)} s</td></tr>`;
      html += "</tbody></table></div>";
    } else html += '<p class="muted">No windows found in this interval.</p>';
    html += `<details data-samples="${key}"><summary>Sampled geometry (${out.samples.length})</summary><div class="table-wrap"></div></details></article>`;
  }
  box.innerHTML = html;
  if ($("save-run")) $("save-run").disabled = running;
  nextWindows(
    report,
    Date.parse(doc.interval.start) +
      (Date.parse(doc.interval.end) - Date.parse(doc.interval.start)) * time,
  );
  if ($("save-run"))
    $("save-run").onclick = () =>
      modal(
        "Save named run",
        '<label class="field">Run name<input name="run_name" required maxlength="150" value="' +
          esc(a.name) +
          '"></label>',
        "Save run",
        async (f) => {
          const current = session,
            snapshot = report;
          const saved = await api("name-run", {
            id: capturedRun,
            name: f.get("run_name"),
          });
          if (current === session && snapshot === report) {
            savedRun = saved.id;
            results();
          }
        },
      );
  for (const button of box.querySelectorAll("[data-gap]"))
    button.onclick = () => {
      stop();
      time =
        (Date.parse(button.dataset.gap) - Date.parse(doc.interval.start)) /
        (Date.parse(doc.interval.end) - Date.parse(doc.interval.start));
      drawTime();
      $("map-area").scrollIntoView({ block: "center" });
    };
  $("export-result").onclick = () =>
    download(
      id + ".result.json",
      JSON.stringify(report, null, 2),
      "application/json",
    );
  box.querySelectorAll("[data-samples]").forEach(
    (details) =>
      (details.ontoggle = () => {
        const wrap = details.lastElementChild;
        if (!details.open || wrap.childElementCount) return;
        const rows =
          report.result.steps[details.dataset.samples].output.samples;
        wrap.innerHTML =
          "<table><thead><tr><th>UTC</th><th>Elevation</th><th>Off-axis</th><th>Elevation margin</th><th>Sensor margin</th><th>Limiting constraint</th><th>Observable</th></tr></thead><tbody>" +
          rows
            .map(
              (s) =>
                `<tr><td>${stamp(s.time)}</td><td>${s.elevation_deg.toFixed(2)}°</td><td>${s.off_axis_deg.toFixed(2)}°</td><td>${s.elevation_margin_deg == null ? "—" : s.elevation_margin_deg.toFixed(2) + "°"}</td><td>${s.sensor_margin_deg == null ? "—" : s.sensor_margin_deg.toFixed(2) + "°"}</td><td>${esc(s.limiting_constraint)}</td><td>${s.observable ? "Yes" : "No"}</td></tr>`,
            )
            .join("") +
          "</tbody></table>";
      }),
  );
  box.querySelectorAll("[data-window]").forEach(
    (b) =>
      (b.onclick = () => {
        stop();
        const p = report.pairs[b.dataset.pair],
          w =
            report.result.steps[b.dataset.pair].output.windows[
              Number(b.dataset.window)
            ];
        time =
          (Date.parse(w.start) - Date.parse(doc.interval.start)) /
          (Date.parse(doc.interval.end) - Date.parse(doc.interval.start));
        select(p.sensor, p.target);
        $("map-area").scrollIntoView({ block: "center" });
      }),
  );
}
function render() {
  $("scenario-title").textContent = doc.name;
  $("save-state").textContent = dirty() ? "Unsaved changes" : "Saved";
  explorer();
  inspector();
  refreshScene();
  drawTime();
  results();
}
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
$("example").onclick = safe(async () =>
  openDoc(await api("example"), null, null, "opportunities"),
);
$("home").onclick = () => {
  if (doc) guard(safe(library));
};
$("brand").onclick = (e) => {
  e.preventDefault();
  $("home").click();
};
$("scenario-edit").onclick = () =>
  scenarioForm(doc, (v) => apply({ ...doc, ...v }, selected), false);
$("add-platform").onclick = () =>
  menu("Add platform", [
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
function browseRuns() {
  return savedRuns(api, (r, id) =>
    guard(() => {
      openDoc(r.scenario, null, null, r.analysis_id);
      report = r;
      savedRun = id;
      results();
    }),
  );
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
            await api("stop", {});
            // Let the dialog finish submitting and pending renders finish safely.
            stop();
            clearTimeout(noticeTimer);
            ++session;
            ++sceneGeneration;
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
  if (dirty()) {
    e.preventDefault();
    e.returnValue = "";
  }
});
window.addEventListener("keydown", (e) => {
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
