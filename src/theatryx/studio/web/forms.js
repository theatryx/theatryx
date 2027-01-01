export const $ = (id) => document.getElementById(id);
export const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
export const utc = (value) => {
  const date = new Date(value.endsWith("Z") ? value : value + "Z");
  if (!Number.isFinite(date.getTime()))
    throw Error("Enter a valid UTC date and time");
  return date.toISOString();
};
const localTime = (value) => value.replace(/Z$/, "");
const input = (name, label, value, type = "text", attrs = "") =>
  `<label class="field">${esc(label)}<input required name="${name}" type="${type}" value="${esc(value)}" ${attrs}></label>`;
const nameInput = (v) => input("name", "Name", v, "text", 'maxlength="150"');
const num = (name, label, value, min, max) =>
  input(
    name,
    label,
    value,
    "number",
    `step="any" ${min == null ? "" : 'min="' + min + '"'} ${max == null ? "" : 'max="' + max + '"'}`,
  );
const time = (name, label, val) =>
  input(name, label, localTime(val), "datetime-local", 'step="0.001"');
const intervalFields = (i) =>
  time("start", "Start (UTC)", i.start) + time("end", "End (UTC)", i.end);
const readInterval = (f) => ({
  start: utc(f.get("start")),
  end: utc(f.get("end")),
});
const readName = (f) => f.get("name").trim();
const n = (f, k) => Number(f.get(k));
const advanced = (label, fields) =>
  `<details><summary>${label}</summary>${fields}</details>`;
const choices = (name, items, chosen) =>
  items
    .map(
      ([id, title]) =>
        `<label class="check"><input type="checkbox" name="${name}" value="${esc(id)}" ${chosen.includes(id) ? "checked" : ""}> ${esc(title)}</label>`,
    )
    .join("") || '<span class="muted">No objects available yet.</span>';
const dialog = $("dialog"),
  form = $("form");
let submit;
export function modal(title, html, label, fn, setup) {
  if (dialog.open) dialog.close();
  $("dialog-heading").textContent = title;
  $("fields").innerHTML = html;
  $("form-error").textContent = "";
  $("submit").textContent = label || "Apply";
  $("submit").hidden = !fn;
  $("submit").disabled = false;
  submit = fn;
  form.oninput = null;
  form.onchange = null;
  dialog.showModal();
  setup?.(form);
  $("fields").scrollTop = 0;
  form.querySelector("input,select,#fields button")?.focus();
}
dialog.addEventListener("close", () => {
  if (!dialog.open) $("fields").replaceChildren();
});

export function propertiesForm(changed, revert) {
  return (_title, html, label, submit, setup) => {
    const form = $("properties");
    form.innerHTML = html +
      '<div class="form-controls"><span id="edit-error" role="alert"></span>' +
      '<button class="primary" type="submit" disabled>' + esc(label) + '</button>' +
      '<button type="button" id="revert" disabled>Revert</button></div>';
    const apply = form.querySelector('[type="submit"]');
    $("revert").onclick = revert;
    setup?.(form);
    function mark(e) {
      if (e.target.type === "search") return;
      apply.disabled = $("revert").disabled = false;
      changed(true);
    }
    form.addEventListener("input", mark);
    form.addEventListener("change", mark);
    form.onsubmit = async (e) => {
      e.preventDefault();
      if (apply.disabled) return;
      const values = new FormData(form);
      form.inert = true;
      try {
        await submit(values);
      } catch (error) {
        form.querySelector("#edit-error").textContent = error.message;
      } finally {
        form.inert = false;
      }
    };
  };
}
$("cancel").onclick = $("close").onclick = () => dialog.close();
form.onsubmit = async (e) => {
  e.preventDefault();
  if (!submit || $("submit").disabled) return;
  const handler = submit;
  $("submit").disabled = true;
  try {
    const keepOpen = await handler(new FormData(form));
    if (keepOpen === false) return;
    if (submit === handler && dialog.open) dialog.close();
  } catch (err) {
    $("form-error").textContent = err.message;
  } finally {
    if (submit === handler) $("submit").disabled = false;
  }
};
export function menu(title, options) {
  modal(
    title,
    options
      .map(
        ([name, help], i) =>
          `<button type="button" class="chooser" data-i="${i}">${esc(name)}<small>${esc(help)}</small></button>`,
      )
      .join(""),
    null,
    null,
    (root) => {
      root.querySelectorAll("[data-i]").forEach(
        (b) =>
          (b.onclick = () => {
            dialog.close();
            options[Number(b.dataset.i)][2]();
          }),
      );
    },
  );
}
export function scenarioForm(doc, apply, isNew) {
  modal(
    isNew ? "New scenario" : "Scenario settings",
    nameInput(doc.name) + intervalFields(doc.interval) +
      '<label class="field">Observation model<select name="model_version">' +
      '<option value="1">1 · Search grid only</option>' +
      '<option value="2">2 · Search and sample grids</option>' + (isNew?"":'<option value="3">3 · Engineering constraints</option><option value="4">4 · Engineering fidelity</option>') + '</select></label>' +
      "<small>Model 2 searches at sample times too. Model 3 adds engineering inputs and moving platforms. All finite grids may miss short events. Use a copy when upgrading.</small>",
    isNew ? "Create scenario" : "Apply changes",
    (f) => apply({ name: readName(f), interval: readInterval(f), model_version: f.get("model_version") }),
    (root) => { root.elements.model_version.value = doc.model_version; if(doc.engineering) for(const option of root.elements.model_version.options)option.disabled=Number(option.value)<Number(doc.model_version); },
  );
}
export function facilityForm(old, apply, place, show = modal) {
  const p = old?.location || {
    latitude_deg: 0,
    longitude_deg: 0,
    ellipsoid_height_m: 0,
  };
  function open(name, lat, lon, height, mask, role) {
    show(
      old ? "Edit facility" : "Add facility",
        num("mask", "Minimum elevation (°)", mask, 0, 90) +
      nameInput(name) +
        '<label class="field">Ground object type<select name="role"><option>Facility</option><option>Place</option><option>Target</option></select></label>' +
        '<button type="button" id="pick-map">Place on map</button>' +
        num("lat", "Latitude (° north)", lat, -90, 90) +
        num("lon", "Longitude (° east)", lon, -180, 180) +
        num("height", "WGS 84 ellipsoidal height (m)", height, 0),
      old ? "Apply changes" : "Add facility",
      (f) =>
        apply({
          name: readName(f),
          role: f.get("role"),
          location: {
            frame: "EPSG:4979",
            latitude_deg: n(f, "lat"),
            longitude_deg: n(f, "lon"),
            ellipsoid_height_m: n(f, "height"),
          },
          minimum_elevation_deg: n(f, "mask"),
        }),
      (root) => {
        root.elements.role.value = role;
        const pick = root.querySelector("#pick-map");
        pick.hidden = !place;
        pick.onclick = () => {
          const f = new FormData(root);
          if (show !== modal) {
            place((a, b) => {
              root.elements.lat.value = a.toFixed(5);
              root.elements.lon.value = b.toFixed(5);
              root.dispatchEvent(new Event("input"));
            });
            return;
          }
          dialog.close();
          place((a, b) =>
            open(
              f.get("name"),
              a.toFixed(5),
              b.toFixed(5),
              f.get("height"),
              f.get("mask"),
              f.get("role"),
            ),
          );
        };
      },
    );
  }
  open(
    old?.name || "New facility",
    p.latitude_deg,
    p.longitude_deg,
    p.ellipsoid_height_m,
    old?.minimum_elevation_deg ?? 5,
    old?.role || "Facility",
  );
}
export function satelliteForm(old, interval, apply, show = modal) {
  const o = old?.orbit || {
    epoch: interval.start,
    semimajor_axis_km: 6978.137,
    eccentricity: 0,
    inclination_deg: 52,
    ascending_node_deg: 0,
    argument_of_periapsis_deg: 0,
    mean_anomaly_deg: 0,
  };
  const presets =
    '<label class="field">Orbit preset<select name="preset"><option value="custom">Current elements</option><option value="circular">Circular survey orbit</option><option value="elliptical">Elliptical survey orbit</option></select></label>';
  const angle = (key, title) => num(key, title, o[key], 0, 359.999999999);
  show(
    old ? "Edit satellite" : "Add satellite",
    nameInput(old?.name || "New satellite") +
      presets +
      num(
        "alt",
        "Perigee altitude above equatorial radius (km)",
        (o.semimajor_axis_km * (1 - o.eccentricity) - 6378.137).toFixed(6),
        0.000001,
      ) +
      num("inclination_deg", "Inclination (°)", o.inclination_deg, 0, 180) +
      advanced(
        "Orbital elements",
        time("epoch", "Epoch (UTC)", o.epoch) +
          num("eccentricity", "Eccentricity", o.eccentricity, 0, 0.949999999) +
          angle("ascending_node_deg", "Ascending node (°)") +
          angle("argument_of_periapsis_deg", "Argument of periapsis (°)") +
          angle("mean_anomaly_deg", "Mean anomaly at epoch (°)"),
      ),
    old ? "Apply changes" : "Add satellite",
    (f) =>
      apply({
        name: readName(f),
        orbit: {
          ...(o.propagator?{propagator:o.propagator}:{}),
          frame: "GCRS",
          epoch: utc(f.get("epoch")),
          semimajor_axis_km:
            (6378.137 + n(f, "alt")) / (1 - n(f, "eccentricity")),
          eccentricity: n(f, "eccentricity"),
          inclination_deg: n(f, "inclination_deg"),
          ascending_node_deg: n(f, "ascending_node_deg"),
          argument_of_periapsis_deg: n(f, "argument_of_periapsis_deg"),
          mean_anomaly_deg: n(f, "mean_anomaly_deg"),
        },
      }),
    (root) => {
      const fields = root.elements;
      fields.preset.value = old ? "custom" : "circular";
      fields.preset.onchange = () => {
        const preset = fields.preset.value;
        if (preset === "custom") return;
        Object.entries({
          alt: preset === "circular" ? 600 : 500,
          eccentricity: preset === "circular" ? 0 : 0.12,
          inclination_deg: preset === "circular" ? 52 : 64,
          ascending_node_deg: 0,
          argument_of_periapsis_deg: 0,
          mean_anomaly_deg: 0,
          epoch: localTime(interval.start),
        }).forEach(([k, v]) => (fields[k].value = v));
      };
      root.oninput = (e) => {
        if (fields.preset && !["preset", "name"].includes(e.target.name))
          fields.preset.value = "custom";
      };
    },
  );
}
export function constellationGroups(doc) {
  const groups = new Map();
  for (const [id, sat] of Object.entries(doc.satellites)) {
    if (!sat.constellation) continue;
    if (!groups.has(sat.constellation)) groups.set(sat.constellation, []);
    groups.get(sat.constellation).push(id);
  }
  return groups;
}

export function constellationForm(doc, apply) {
  const names = new Set(
    Array.from(constellationGroups(doc).keys(), (name) => name.toLowerCase()),
  );
  let initialName = "Survey";
  for (let i = 2; names.has(initialName.toLowerCase()); i++)
    initialName = "Survey " + i;
  const remaining = 100 - Object.keys(doc.satellites).length;
  const integer = (name, label, value, min) =>
    input(name, label, value, "number", `min="${min}" max="100" step="1"`);
  const planes = Math.min(3, Math.max(1, remaining));
  const perPlane = Math.min(4, Math.max(1, Math.floor(remaining / planes)));
  modal(
    "Build a constellation",
    input(
      "name",
      "Constellation name",
      initialName,
      "text",
      'maxlength="130"',
    ) +
      '<label class="field">Layout<select name="pattern" aria-label="Layout"><option value="delta">Walker Delta · planes over 360°</option><option value="star">Walker Star · planes over 180°</option></select></label>' +
      '<div class="fleet-grid">' +
      integer("planes", "Orbital planes", planes, 1) +
      integer("satellites_per_plane", "Satellites per plane", perPlane, 1) +
      '</div><p id="fleet-count" class="info" aria-live="polite"></p>' +
      num(
        "altitude_km",
        "Circular altitude above equatorial radius (km)",
        600,
        0.000001,
      ) +
      num("inclination_deg", "Inclination (°)", 52, 0, 180) +
      advanced(
        "Phasing and epoch",
        integer("phasing", "Interplane phasing factor", 0, 0) +
          "<small>Zero aligns the first satellites in each plane. Each increment advances the next plane by 360° divided by the total satellite count.</small>" +
          num(
            "ascending_node_deg",
            "First ascending node (°)",
            0,
            0,
            359.999999999,
          ) +
          num(
            "argument_of_latitude_deg",
            "First argument of latitude (°)",
            0,
            0,
            359.999999999,
          ) +
          time("epoch", "Epoch (UTC)", doc.interval.start),
      ) +
      '<label class="check"><input type="checkbox" name="with_sensor"> Attach a nadir sensor to every satellite</label>' +
      num(
        "sensor_half_angle_deg",
        "Sensor cone half-angle (°)",
        20,
        0.000001,
        90,
      ),
    "Add constellation",
    (f) =>
      apply({
        name: readName(f),
        design: {
          pattern: f.get("pattern"),
          planes: n(f, "planes"),
          satellites_per_plane: n(f, "satellites_per_plane"),
          phasing: n(f, "phasing"),
          altitude_km: n(f, "altitude_km"),
          inclination_deg: n(f, "inclination_deg"),
          ascending_node_deg: n(f, "ascending_node_deg"),
          argument_of_latitude_deg: n(f, "argument_of_latitude_deg"),
          epoch: utc(f.get("epoch")),
        },
        sensor_half_angle_deg: f.has("with_sensor")
          ? n(f, "sensor_half_angle_deg")
          : null,
      }),
    (root) => {
      const fields = root.elements;
      function update() {
        const p = fields.planes.valueAsNumber,
          s = fields.satellites_per_plane.valueAsNumber;
        const total = p * s;
        fields.phasing.max = Math.max(0, p - 1);
        fields.sensor_half_angle_deg.disabled = !fields.with_sensor.checked;
        fields.sensor_half_angle_deg.parentElement.hidden =
          !fields.with_sensor.checked;
        const validCount =
          Number.isInteger(p) && Number.isInteger(s) && p > 0 && s > 0;
        const validPhase = fields.phasing.validity.valid;
        $("fleet-count").textContent = !validCount
          ? "Enter a whole number for both counts."
          : total > remaining
            ? `${total} satellites selected. This scenario has room for ${Math.max(0, remaining)} more.`
            : !validPhase
              ? `Set interplane phasing between 0 and ${p - 1}.`
              : `${total} satellite${total === 1 ? "" : "s"}${fields.with_sensor.checked ? " with a sensor on each" : ""} will be added.`;
        $("submit").disabled = !validCount || total > remaining || !validPhase;
      }
      root.oninput = update;
      update();
    },
  );
}

export function sensorForm(old, parent, ground, apply, targets = {}, show = modal) {
  const m = old?.mount || {
    mode: "fixed",
    half_angle_deg: 20,
    tilt_deg: 0,
    bearing_deg: 0,
    steering_limit_deg: 60,
  };
  show(
    old ? "Edit sensor" : "Add sensor",
    (!old?'<label class="field">Synthetic sensor preset<select id="sensor-preset"><option value="">Custom</option><option value="cone">Fixed cone</option><option value="image">Rectangular imager</option><option value="tracker">Steerable telescope</option></select></label>':"") +
    nameInput(old?.name || "New sensor") +
      '<label class="field">Pointing<select name="mode" aria-label="Pointing"><option value="fixed">Fixed direction</option><option value="tracking">Ideal target tracking</option></select></label>' +
      '<label class="field">Tracking target<select name="target"><option value="">Each selected object independently</option>' +
      Object.entries(targets)
        .map(
          ([id, v]) =>
            '<option value="' + esc(id) + '">' + esc(v.name) + "</option>",
        )
        .join("") +
      "</select></label>" +
      '<label class="field">Pattern<select name="pattern"><option value="cone">Circular cone</option><option value="rectangle">Rectangle</option></select></label>' +
      num(
        "half_angle_deg",
        "Field of view half-angle (°)",
        m.half_angle_deg,
        0.000001,
        90,
      ) +
      num(
        "tilt_deg",
        ground ? "Tilt from zenith (°)" : "Tilt from radial nadir (°)",
        m.tilt_deg,
        0,
        180,
      ) +
      num(
        "vertical_half_angle_deg",
        "Rectangular vertical half-angle (°)",
        m.rectangle?.vertical_half_angle_deg ?? 10,
        0.000001,
        89.999999,
      ) +
      num(
        "roll_deg",
        "Rectangular roll (°)",
        m.rectangle?.roll_deg ?? 0,
        -180,
        180,
      ) +
      num(
        "bearing_deg",
        ground
          ? "Bearing from north toward east (°)"
          : "Bearing from along-track toward orbit normal (°)",
        m.bearing_deg,
        0,
        359.999999999,
      ) +
      num(
        "steering_limit_deg",
        "Maximum tracking offset from mount axis (°)",
        m.steering_limit_deg,
        0,
        180,
      ),
    old ? "Apply changes" : "Attach sensor",
    (f) =>
      apply({
        name: readName(f),
        platform: parent,
        target: f.get("mode") === "tracking" ? f.get("target") || null : null,
        mount: {
          mode: f.get("mode"),
          half_angle_deg: n(f, "half_angle_deg"),
          tilt_deg: n(f, "tilt_deg"),
          bearing_deg: n(f, "bearing_deg"),
          steering_limit_deg: n(f, "steering_limit_deg"),
          rectangle:
            f.get("pattern") === "rectangle"
              ? {
                  vertical_half_angle_deg: n(f, "vertical_half_angle_deg"),
                  roll_deg: n(f, "roll_deg"),
                }
              : null,
        },
      }),
    (root) => {
      const mode = root.elements.mode;
      const pattern = root.elements.pattern;
      pattern.value = m.rectangle ? "rectangle" : "cone";
      const changePattern = () => {
        for (const key of ["vertical_half_angle_deg", "roll_deg"])
          root.elements[key].parentElement.hidden = pattern.value === "cone";
        root.elements.half_angle_deg.max =
          pattern.value === "cone" ? 90 : 89.999999;
      };
      pattern.onchange = changePattern;
      changePattern();
      mode.value = m.mode;
      root.elements.target.value = old?.target || "";
      const change = () => {
        root.elements.target.parentElement.hidden = mode.value === "fixed";
        root.elements.steering_limit_deg.parentElement.hidden =
          mode.value === "fixed";
      };
      mode.onchange = change;
      change();
      if(!old)$("sensor-preset").onchange=e=>{
        const choice=e.target.value;
        if(!choice)return;
        const image=choice==="image",track=choice==="tracker";
        mode.value=track?"tracking":"fixed";
        pattern.value=image?"rectangle":"cone";
        root.elements.name.value=e.target.selectedOptions[0].textContent;
        root.elements.half_angle_deg.value=image?12:15;
        root.elements.vertical_half_angle_deg.value=8;
        root.elements.steering_limit_deg.value=track?(ground?85:60):0;
        root.elements.tilt_deg.value=0;
        root.elements.bearing_deg.value=0;
        changePattern();change();
      };
    },
  );
}
export function analysisForm(old, doc, apply, startingSensor, show = modal) {
  const settings = old?.settings || {
    sample_step_s: 60,
    search_step_s: 20,
    tolerance_s: 0.1,
  };
  const platforms = { ...doc.facilities, ...doc.satellites };
  const groups = constellationGroups(doc);
  const groupChoices = (field) =>
    Array.from(groups, ([name, members]) => {
      const ids =
        field === "targets"
          ? members
          : Object.keys(doc.sensors).filter((id) =>
              members.includes(doc.sensors[id].platform),
            );
      return ids.length
        ? `<button type="button" class="fleet-choice" data-field="${field}" data-members="${esc(JSON.stringify(ids))}">${esc(name)} · ${ids.length} ${field === "targets" ? "satellites" : "sensors"}</button>`
        : "";
    }).join("");
  const pending = Object.entries(doc.sources || {}).filter(
    ([id]) => !platforms[id] && !doc.sensors[id],
  );
  const compatible = startingSensor
    ? doc.engineering ? Object.keys(platforms).filter(k=>k!==doc.sensors[startingSensor].platform) : Object.keys(
        doc.facilities[doc.sensors[startingSensor].platform]
          ? doc.satellites
          : doc.facilities,
      )
    : [];
  show(
    old ? "Edit analysis" : "New observation analysis",
    nameInput(old?.name || "Observation opportunities") +
      "<fieldset><legend>Observing sensors</legend>" +
      groupChoices("sensors") +
      choices(
        "sensors",
        Object.entries(doc.sensors)
          .map(([id, s]) => [id, s.name + " · " + platforms[s.platform].name])
          .concat(
            pending
              .filter(([, s]) => s.kind === "Sensor")
              .map(([id, s]) => [id, s.name + " · needs input"]),
          ),
        old?.sensors || (startingSensor ? [startingSensor] : []),
      ) +
      "</fieldset>" +
      "<fieldset><legend>Observed platforms</legend>" +
      groupChoices("targets") +
      choices(
        "targets",
        Object.entries(platforms)
          .map(([id, p]) => [id, p.name])
          .concat(
            pending
              .filter(([, s]) =>
                [
                  "Facility",
                  "Satellite",
                  "Place",
                  "Target",
                  "Ephemeris",
                ].includes(s.kind),
              )
              .map(([id, s]) => [id, s.name + " · needs input"]),
          ),
        old?.targets || (compatible.length === 1 ? compatible : []),
      ) +
      "</fieldset>" +
      '<p class="muted" id="pair-count"></p>' +
      advanced(
        "Time and calculation settings",
        '<label class="check"><input type="checkbox" name="custom"> Use a custom interval</label><div id="custom-times">' +
          intervalFields(old?.interval || doc.interval) +
          "</div>" +
          num(
            "sample_step_s",
            "Sample interval (s)",
            settings.sample_step_s,
            0.000001,
          ) +
          num(
            "search_step_s",
            "Event search step (s)",
            settings.search_step_s,
            0.000002,
          ) +
          num(
            "tolerance_s",
            "Boundary tolerance (s)",
            settings.tolerance_s,
            0.000001,
          ),
      ),
    old ? "Apply changes" : "Create analysis",
    (f) =>
      apply({
        name: readName(f),
        sensors: f.getAll("sensors"),
        targets: f.getAll("targets"),
        interval: f.get("custom") ? readInterval(f) : null,
        settings: {
          sample_step_s: n(f, "sample_step_s"),
          search_step_s: n(f, "search_step_s"),
          tolerance_s: n(f, "tolerance_s"),
        },
      }),
    (root) => {
      root.elements.custom.checked = !!old?.interval;
      for (const group of root.querySelectorAll("fieldset")) {
        const rows = [...group.querySelectorAll(".check")];
        if (rows.length < 3) continue;
        const tools = document.createElement("div");
        tools.className = "tools";
        tools.innerHTML = '<input type="search" placeholder="Filter by name" aria-label="Filter ' +
          esc(group.querySelector("legend").textContent.toLowerCase()) +
          '"><button type="button">Select visible</button><button type="button">Clear visible</button>';
        group.querySelector("legend").after(tools);
        tools.firstChild.oninput = (event) => {
          for (const row of rows)
            row.hidden = !row.textContent.toLowerCase().includes(event.target.value.trim().toLowerCase());
        };
        tools.querySelectorAll("button").forEach((button, i) => {
          button.onclick = () => {
            for (const row of rows) if (!row.hidden) row.firstChild.checked = i === 0;
            root.dispatchEvent(new Event("change"));
          };
        });
      }
      root.querySelectorAll("[data-members]").forEach((button) => {
        button.onclick = () => {
          const ids = new Set(JSON.parse(button.dataset.members));
          const boxes = Array.from(
            root.querySelectorAll(`input[name="${button.dataset.field}"]`),
          ).filter((b) => ids.has(b.value));
          const select = boxes.some((b) => !b.checked);
          boxes.forEach((b) => (b.checked = select));
          root.dispatchEvent(new Event("change"));
        };
      });
      const update = () => {
        const f = new FormData(root);
        root.querySelectorAll("[data-members]").forEach((button) => {
          const selected = new Set(f.getAll(button.dataset.field));
          button.setAttribute(
            "aria-pressed",
            JSON.parse(button.dataset.members).every((id) => selected.has(id)),
          );
        });
        root.querySelector("#custom-times").hidden = !f.get("custom");
        for (const el of root.querySelectorAll("#custom-times input")) el.disabled = !f.get("custom");
        const count = f
          .getAll("sensors")
          .flatMap((id) =>
            f
              .getAll("targets")
              .filter(
                (t) =>
                  doc.sensors[id] &&
                  platforms[t] &&
                  (!doc.sensors[id].target || doc.sensors[id].target === t) &&
                  (doc.engineering ? doc.sensors[id].platform!==t : !!doc.facilities[doc.sensors[id].platform] !== !!doc.facilities[t]),
              ),
          ).length;
        root.querySelector("#pair-count").textContent =
          count +
          " compatible sensor–object " +
          (count === 1 ? "pair" : "pairs");
      };
      root.onchange = update;
      update();
    },
  );
}
