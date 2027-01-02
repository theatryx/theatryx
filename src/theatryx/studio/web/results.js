import { $, esc, modal } from "./forms.js";
import { comparisonHtml, runActions, nextWindows } from "./runs.js";

const views = ["Overview", "Windows", "Gaps", "Geometry", "Compare", "Run history"];
const seconds = n => n == null ? "—" : n.toFixed(6);
const angle = n => n == null ? "—" : n.toFixed(3);
const label = (s, id) => Object.hasOwn(s.sensors,id) ? s.sensors[id].name+" · "+(s.facilities[s.sensors[id].platform]||s.satellites[s.sensors[id].platform])?.name : (s.facilities[id] || s.satellites[id])?.name || id;
const pairName = (s, p) => label(s, p.sensor) + " → " + label(s, p.target);
const stamp = value => value.replace("T", " ");
const warnings = r => (r.warnings || []).map(w => `<p class="warn">${esc(w)}</p>`).join("");
const targets = r => r.coverage.steps.coverage.output.targets;

function overview(r) {
  const s = r.scenario, a = s.analyses[r.analysis_id];
  const interval = a.interval || s.interval;
  const orientation = s.earth_orientation;
  const info = Object.entries(r.orbit_evidence || {}).map(([id, orbit]) =>
    orbit.epoch_utc ? `<p class="warn">${esc(label(s, id))} · Analysis minus element epoch (days)
      ${orbit.start_offset_days.toFixed(3)} to ${orbit.end_offset_days.toFixed(3)} · Review orbit age and maneuvers.</p>` : "").join("");
  return `<table><thead><tr><th>Observed target</th><th>Covered (s)</th><th>Coverage</th>
    <th>Longest gap (s)</th><th>At playback time (UTC)</th></tr></thead><tbody>` +
    Object.entries(targets(r)).map(([id, c]) =>
      `<tr><th>${esc(label(s, id))}</th>` + (c ?
        `<td>${seconds(c.covered_seconds)}</td><td>${c.percent.toFixed(2)}%</td><td>${seconds(c.longest_gap_seconds)}</td><td data-next="${esc(id)}"></td>` :
        '<td colspan="4">No evaluated pair</td>') + "</tr>").join("") +
    `</tbody></table><p>Model ${esc(s.model_version)} · ${esc(interval.start)} – ${esc(interval.end)} · Sample ${a.settings.sample_step_s} s · Search ${a.settings.search_step_s} s · Tolerance ${a.settings.tolerance_s} s</p>
    <p class="muted">Geometric opportunities only. Overlaps count once per target. Independent tracking assumes no scheduling or delivery constraints. Short events can be missed.</p>` +
    info + (orientation ? `<p>Earth orientation · ${esc([...new Set(orientation.days.map(d => d.status))].join(", "))} · IERS finals2000A</p>` : "");
}

function timeline(report, pairs, stale) {
  const s = report.scenario, span = s.analyses[report.analysis_id].interval || s.interval;
  const start = Date.parse(span.start), length = Date.parse(span.end) - start;
  return pairs.map(([id, p]) => {
    const {windows, samples} = report.result.steps[id].output;
    const observable = samples.filter(row => row.observable).length;
    const buttons = windows.map((w, i) =>
      `<button ${stale ? "disabled" : ""} data-window="${i}" data-pair="${esc(id)}"
        aria-label="Inspect window ${i+1} for ${esc(pairName(s, p))}" title="${esc(w.start)} – ${esc(w.end)}"
        style="left:${100*(Date.parse(w.start)-start)/length}%;width:${100000*w.duration_s/length}%"></button>`).join("");
    return `<div class="track-row pair"><span>${esc(pairName(s, p))} · ${windows.length} windows${!windows.length && observable ? " · " + observable + " observable samples" : ""}</span>
      <div class="track">${buttons}<i class="cursor"></i></div></div>`;
  }).join("");
}

export function resultPanel(api, safe, download, inspect, open) {
  const body = $("result-body"), actions = $("result-actions"), tabs = $("result-tabs");
  let report, id, saved, savedName, stale, baseline, diff, comparisonError, failure, generation = 0;
  let view, now, filters, sorts, pages;
  const pageSize = 100;

  function choose(name) {
    view = name;
    body.scrollTop = 0;
    render();
  }
  for (const name of views) {
    const b = document.createElement("button");
    b.textContent = name;
    b.onclick = () => choose(name);
    tabs.append(b);
  }

  function reset() {
    ++generation;
    report = id = baseline = diff = comparisonError = failure = null;
    stale = saved = false;
    filters = {};
    sorts = {};
    pages = {};
    choose("Overview");
  }

  async function compare() {
    diff = comparisonError = null;
    const token = ++generation;
    render();
    if (!baseline || !id || baseline.id === id) return;
    try {
      const result = await api("compare", {baseline: baseline.id, candidate: id});
      if (generation !== token) return;
      diff = result;
    } catch (e) {
      if (generation !== token) return;
      comparisonError = e.message;
    }
    render();
  }

  function nameRun(pin) {
    const current = id;
    const title = report.scenario.analyses[report.analysis_id].name;
    modal(pin ? "Pin as baseline" : "Save named run",
      `<label class="field">Run name<input name="run_name" required maxlength="150" value="${esc(title)}"></label>
       <p>Saves this exact run and its inputs, independently of scenario edits.</p>`,
      pin ? "Pin baseline" : "Save run", async f => {
        const name = f.get("run_name").trim();
        await api("name-run", {id: current, name});
        if (current !== id) return;
        saved = true;
        savedName = name;
        if (pin) baseline = {id, name};
        render();
      });
  }

  function toolbar() {
    actions.replaceChildren();
    if (!report) return;
    actions.innerHTML =
      (stale ? '<b class="warn">Previous inputs</b>' : "") +
      (saved && id !== baseline?.id ? `<strong title="${esc(savedName)}">Run · ${esc(savedName)}</strong>` : "") +
      (baseline ? `<strong title="${esc(baseline.name)}">Baseline · ${esc(baseline.name)}</strong><button id="unpin">Unpin</button>` :
        '<button id="pin">Pin as baseline</button>') +
      '<span class="grow"></span>' + runActions(saved ? id : null) +
      '<button id="export-result">Export result JSON</button>';
    if ($("save-run")) $("save-run").onclick = () => nameRun(false);
    if ($("unpin")) $("unpin").onclick = () => { baseline = null; compare(); };
    if ($("pin")) $("pin").onclick = () => {
      if (!saved) return nameRun(true);
      baseline = {id, name: savedName};
      compare();
    };
    $("export-result").onclick = () =>
      download(report.analysis_id + ".result.json", JSON.stringify(report, null, 2), "application/json");
  }

  async function history() {
    const region = $("history");
    try {
      const rows = await api("runs");
      if (!region.isConnected) return;
      region.innerHTML = rows.length ? `<table><thead><tr><th>Named run</th><th>Scenario</th><th>Saved (UTC)</th><th>Actions</th></tr></thead><tbody>` +
        rows.map((r, i) => `<tr><td>${esc(r.name)}</td><td>${esc(r.scenario_name)}</td><td>${esc(r.created)}</td>
        <td><button data-open="${i}">Open snapshot</button> <button data-baseline="${i}">Use as baseline</button></td></tr>`).join("") +
        "</tbody></table>" : "<p>No named runs. Pin a baseline or save a run to keep its exact inputs and results.</p>";
      region.querySelectorAll("[data-open]").forEach(b => b.onclick = safe(async () => {
        const key = rows[b.dataset.open].id;
        const snapshot = await api("runs/" + key);
        if (region.isConnected) open(snapshot, key, rows[b.dataset.open].name);
      }));
      region.querySelectorAll("[data-baseline]").forEach(b => b.onclick = () => {
        baseline = rows[b.dataset.baseline];
        view = "Compare";
        compare();
      });
    } catch (e) {
      region.textContent = e.message;
    }
  }

  function comparison() {
    if (!baseline) return "<p>Pin this result as the baseline or choose one in Run history. Change an input and rerun to compare.</p>";
    if (id === baseline.id) return "<p>Baseline pinned. Change a parameter in Properties, apply it and run again.</p>";
    if (comparisonError) return `<p class="warn">Comparison unavailable · ${esc(comparisonError)}</p>`;
    if (!diff) return "<p>Comparing runs…</p>";
    return comparisonHtml(diff, report);
  }

  function events() {
    const gaps = view === "Gaps", samples = view === "Geometry";
    if(samples&&report.detail==="summary")return "<p>Summary retained windows and coverage. Choose Full and rerun to inspect individual samples.</p>";
    const s = report.scenario;
    const groups = Object.entries(gaps ? targets(report) : report.pairs);
    const options = groups.map(([key, p]) =>
      [key, gaps ? label(s, key) : pairName(s, p)]);
    const selected = options.some(([k]) => k === filters[view]) ? filters[view] : "";
    const pairs = groups.filter(([k]) => !selected || k === selected);
    const headers = samples ?
      ["Sensor → target", "UTC", "Elevation (°)", "Off-axis (°)", "Elevation margin (°)", "Sensor margin (°)", "Limiting constraint", "Observable"] :
      [gaps ? "Target" : "Sensor → target", "Entry (UTC)", "Exit (UTC)", "Duration (s)", "Clipped at"];
    const rows = [];
    const empty = [];
    for (const [key, p] of pairs) {
      const name = gaps ? label(s, key) : pairName(s, p);
      if (!p) { empty.push(esc(name) + " · No evaluated pair"); continue; }
      const out = gaps ? p : report.result.steps[key].output;
      const items = gaps ? out.gaps : samples ? out.samples : out.windows;
      if(!items.length){
        let text=esc(name)+" · No "+view.toLowerCase()+" detected";
        if(!gaps&&!samples){
          const config=s.analyses[report.analysis_id],span=config.interval||s.interval;
          text+=" · Evaluated "+esc(span.start+" – "+span.end)+" at "+esc(config.settings.search_step_s)+" s search spacing. A shorter event may have been missed. ";
          const margin=x=>Math.min(x.elevation_margin_deg,x.sensor_margin_deg);
          const best=out.samples?.reduce((a,b)=>Number.isFinite(margin(b))&&(!a||margin(b)>margin(a))?b:a,null);
          if(best)text+="Best sampled minimum of elevation and sensor margins "+angle(margin(best))+"° at "+esc(best.time)+'. <button data-geometry="'+esc(key)+'">Inspect geometry</button> ';
          else text+="Choose Full for sampled geometry. ";
          text+='<button data-spacing>Review search spacing</button>';
        }
        empty.push(text);
      }
      items.forEach((w, index) => {
        const fields = samples ?
          [name, w.time, w.elevation_deg, w.off_axis_deg, w.elevation_margin_deg, w.sensor_margin_deg, w.limiting_constraint, w.observable ? "Yes" : "No"] :
          [name, w.start, w.end, gaps ? differenceSeconds(w.start, w.end) : w.duration_s,
            [w.clipped_start && "Start", w.clipped_end && "End"].filter(Boolean).join(", ") || "—"];
        rows.push({key, index, fields});
      });
    }
    const [column, direction] = sorts[view] || [1, 1];
    rows.sort((a, b) => {
      const x = a.fields[column], y = b.fields[column];
      if (x == null || y == null) return Number(x == null) - Number(y == null);
      if (column === 1 || (!samples && column === 2)) return direction * differenceSeconds(y, x);
      return direction * ((x > y) - (x < y));
    });
    const page = Math.min(pages[view] || 0, Math.max(0, Math.ceil(rows.length / pageSize) - 1));
    const first = page * pageSize;
    const controls = `<div class="tools"><label>Filter <select id="result-filter"><option value="">All ${gaps ? "targets" : "pairs"}</option>` +
      options.map(([key, title]) => `<option value="${esc(key)}" ${key === selected ? "selected" : ""}>${esc(title)}</option>`).join("") +
      `</select></label><span>${rows.length} ${samples ? "samples" : view.toLowerCase()}</span>` +
      (rows.length > pageSize ? `<button id="previous" ${page ? "" : "disabled"}>Previous</button>
      ${first + 1}–${Math.min(first + pageSize, rows.length)}
      <button id="next" ${first + pageSize >= rows.length ? "disabled" : ""}>Next</button>` : "") +
      (samples ? "<span>Margins below zero fail that constraint.</span>" : "") + "</div>";
    const table = "<table><thead><tr>" + headers.map((h, i) =>
      `<th aria-sort="${column === i ? direction === 1 ? "ascending" : "descending" : "none"}"><button class="sort" data-sort="${i}">${h}${column === i ? direction === 1 ? " ↑" : " ↓" : ""}</button></th>`
    ).join("") + "</tr></thead><tbody>" +
      rows.slice(first, first + pageSize).map(({key, index, fields}) => {
        const attrs = gaps ? `data-gap="${esc(key)}"` :
          `data-pair="${esc(key)}" data-${samples ? "sample" : "window"}="${index}"`;
        return `<tr><td>${esc(fields[0])}</td><td><button class="link" ${stale ? "disabled" : ""} ${attrs}
          data-time="${esc(fields[1])}">${esc(stamp(fields[1]))}</button></td>` +
          fields.slice(2).map((value, i) =>
            "<td>" + esc(samples ? i < 4 ? angle(value) : value :
              i === 0 ? stamp(value) : i === 1 ? seconds(value) : value) + "</td>").join("") + "</tr>";
      }).join("") + "</tbody></table>";
    return controls + (view === "Windows" ? timeline(report, pairs, stale) : "") +
      empty.map(t => "<p>" + t + "</p>").join("") + (rows.length ? table : "");
  }

  function clock(t) {
    now = t;
    if (!report || stale) return;
    nextWindows(report, t);
    const s = report.scenario;
    const span = s.analyses[report.analysis_id].interval || s.interval;
    const start = Date.parse(span.start);
    const percent = 100 * (t - start) / (Date.parse(span.end) - start);
    body.querySelectorAll(".cursor").forEach(node => {
      node.hidden = percent < 0 || percent > 100;
      node.style.left = percent + "%";
    });
  }

  function render() {
    for (const b of tabs.children) b.setAttribute("aria-pressed", b.textContent === view);
    toolbar();
    const message = failure ? `<p role="alert" class="warn">Run failed · ${esc(failure)}${report ? " · Showing last completed run." : ""}</p>` : "";
    const content = view === "Run history" ? '<div id="history">Loading saved runs…</div>' :
      !report ? "<p>Run an analysis to see coverage, windows and gaps. Use Run history to open a saved result.</p>" :
      (view === "Compare" && diff ? "" : warnings(report)) +
      (view === "Compare" ? comparison() : view === "Overview" ? overview(report) : events());
    body.innerHTML = message + (report?.detail==="summary"?"<p>Summary · Sample histories omitted</p>":"") + content;
    if(report?.scenario.engineering && view==="Overview" && report.detail!=="summary"){
      body.insertAdjacentHTML("beforeend","<h3>Engineering constraints</h3><p>Open a time in Geometry to inspect values and signed margins.</p>"+
        Object.entries(report.pairs).map(([key,p])=>{
          const o=report.result.steps[key].output,total=ws=>ws.reduce((n,w)=>n+w.duration_s,0).toFixed(2);
          return "<p>"+esc(pairName(report.scenario,p))+" · Geometric "+total(o.geometric_windows)+" s · Usable "+total(o.windows)+" s"+(o.capacity_mb==null?"":" · Potential "+o.capacity_mb.toFixed(2)+" MB")+"</p>";
        }).join(""));
    }
    if (view === "Run history") history();
    if ($("result-filter")) $("result-filter").onchange = (e) => {
      filters[view] = e.target.value;
      pages[view] = 0;
      render();
      $("result-filter").focus();
    };
    if (now != null) clock(now);
  }

  body.onclick = (event) => {
    const b = event.target.closest("button");
    if (!b) return;
    if(b.hasAttribute("data-spacing"))return $("configure").click();
    if(b.dataset.geometry){filters.Geometry=b.dataset.geometry;return choose("Geometry")}
    if (b.dataset.sort != null) {
      const col = Number(b.dataset.sort), [last, order] = sorts[view] || [1, 1];
      sorts[view] = [col, last === col ? -order : 1];
      pages[view] = 0;
      render();
      body.querySelector(`[data-sort="${col}"]`).focus();
    } else if (b.id === "previous" || b.id === "next") {
      pages[view] = (pages[view] || 0) + (b.id === "next" ? 1 : -1);
      render();
    } else if (!stale && (b.dataset.pair || b.dataset.gap)) {
      const pair = report.pairs[b.dataset.pair];
      const utc = b.dataset.time || report.result.steps[b.dataset.pair].output.windows[b.dataset.window].start;
      if (!inspect(utc, pair?.sensor, pair?.target || b.dataset.gap)) return;
      const sample=report.result.steps[b.dataset.pair]?.output.samples[b.dataset.sample];
      if(sample?.metrics){
        const list=values=>'<dl>'+Object.entries(values).map(([k,v])=>'<dt>'+esc(k.replaceAll("_"," "))+'</dt><dd>'+esc(Number(v.toPrecision(7)))+'</dd>').join("")+'</dl>';
        modal(sample.observable?"Feasible sample":"Why unavailable?",'<p>'+esc(utc)+" · "+esc(sample.limiting_constraint)+'</p><h3>Signed margins</h3><small>Negative values indicate failed constraints.</small>'+list(sample.margins)+'<h3>Calculated values</h3>'+list(sample.metrics));
      }
      for (const node of body.querySelectorAll("[data-time], .track button")) {
        const same = node.dataset.pair === b.dataset.pair && node.dataset.window === b.dataset.window &&
          node.dataset.gap === b.dataset.gap && (b.dataset.window != null || node.dataset.time === utc);
        (node.closest("tr") || node).setAttribute("aria-current", same);
      }
    }
  };

  return {
    reset, clock,choose,
    failed(message) { failure = message; render(); },
    markStale(value) { stale = value; failure = null; render(); },
    show(snapshot, key, name, outdated) {
      report = snapshot;
      id = key;
      saved = !!name;
      savedName = name;
      stale = outdated;
      failure = null;
      view = baseline && id !== baseline.id ? "Compare" : "Windows";
      if (view === "Compare" && !baseline) view = "Overview";
      body.scrollTop = 0;
      compare();
    },
  };
}

// Keep fractional UTC seconds when sorting or deriving gap lengths.
function differenceSeconds(a, b) {
  function fraction(t) {
    return Number("0." + (t.split(".")[1]?.slice(0, -1) || "0"));
  }
  return Math.floor(Date.parse(b) / 1000) - Math.floor(Date.parse(a) / 1000) + fraction(b) - fraction(a);
}
