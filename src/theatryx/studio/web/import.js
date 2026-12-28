import {
  $,
  esc,
  modal,
  facilityForm,
  satelliteForm,
  sensorForm,
} from "./forms.js";

function encode(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(Error("Could not read " + file.name));
    reader.readAsDataURL(file);
  });
}

function facts(source) {
  const rows = Object.entries(source.fields)
    .map(([k, v]) => "<dt>" + esc(k) + "</dt><dd>" + esc(v) + "</dd>")
    .join("");
  return (
    "<p>" +
    esc(source.notes.join(" ")) +
    "</p>" +
    (rows ? "<dl>" + rows + "</dl>" : "") +
    "<small>" +
    esc(source.file || "Referenced by parent") +
    "</small>"
  );
}

export function importStudy(api, base, accept) {
  modal(
    "Import STK study",
    '<label class="field">Scenario archive or object files<input id="stk-files" type="file" multiple accept=".vdf,.zip,.sc,.sa,.f,.sn,.t,.plc,.e"></label>' +
      '<label class="field">Or choose a scenario folder<input id="stk-folder" type="file" webkitdirectory multiple></label>' +
      '<p>Include the scenario and its object files to preserve parent relationships. Files are processed locally.</p><label class="check"><input name="linear" type="checkbox"> Use linear interpolation for saved ICRF states even when STK uses a different interpolation method</label>',
    "Preview import",
    async (form) => {
      const folder = Array.from($("stk-folder").files);
      const loose = Array.from($("stk-files").files);
      if (folder.length && loose.length)
        throw Error("Choose a folder or loose files");
      const files = folder.length
        ? folder.filter((f) => /\.(sc|sa|f|sn|t|plc|e)$/i.test(f.name))
        : loose;
      if (
        !files.length ||
        files.length > 4096 ||
        files.reduce((s, f) => s + f.size, 0) > 64 * 1024 * 1024
      )
        throw Error("Choose up to 4096 study files totaling up to 64 MiB");
      const uploads = [];
      for (const f of files)
        uploads.push({
          name: f.webkitRelativePath
            ? f.webkitRelativePath.split("/").slice(1).join("/")
            : f.name,
          data: await encode(f),
        });
      const preview = await api("stk/preview", {
        files: uploads,
        linear: form.has("linear"),
      });
      const rows = Object.values(preview.objects)
        .map(
          (c) =>
            "<details><summary>" +
            esc(c.source.name) +
            " · " +
            esc(c.source.kind) +
            " · " +
            (c.facility ||
            c.satellite ||
            c.sensor ||
            (c.source.kind === "Scenario" && preview.interval)
              ? "Ready"
              : "Needs input") +
            "</summary>" +
            facts(c.source) +
            "</details>",
        )
        .join("");
      const span = base?.interval || preview.interval;
      const dates = span
        ? "<p>Study interval (UTC) " +
          esc(span.start) +
          " to " +
          esc(span.end) +
          "</p>"
        : '<label class="field">Start (UTC)<input name="start" type="datetime-local" required step="0.001"></label><label class="field">End (UTC)<input name="end" type="datetime-local" required step="0.001"></label>';
      modal(
        "Review STK import",
        "<p>" +
          esc(preview.notices.join(" ")) +
          "</p>" +
          dates +
          (base
            ? '<label class="field">Import group name (optional)<input name="namespace" maxlength="120"></label><p>Use a new group to keep separate copies of conflicting objects.</p>'
            : "") +
          '<div class="import-list">' +
          rows +
          '</div><label class="check"><input type="checkbox" name="resolve"> Review native replacements before applying</label>',
        base ? "Add to open scenario" : "Create scenario",
        async (f) => {
          const interval =
            span ||
            Object.fromEntries(
              ["start", "end"].map((key) => [
                key,
                new Date(f.get(key) + "Z").toISOString(),
              ]),
            );
          const staged = await api("stk/apply", {
            preview,
            scenario: base,
            interval,
            namespace: f.get("namespace") || "",
          });
          if (!f.get("resolve")) return accept(staged);
          const review = (draft) =>
            inventory(
              draft,
              async (next) => {
                await api("validate", { scenario: next });
                review(next);
              },
              null,
              {
                label: base ? "Add to open scenario" : "Create scenario",
                finish: () => accept(draft),
              },
            );
          review(staged);
        },
      );
    },
  );
}

export function inventory(doc, apply, place, finalStep = null) {
  const sources = Object.entries(doc.sources || {});
  const actionable = ([id, s]) =>
    !doc.facilities[id] &&
    !doc.satellites[id] &&
    !doc.sensors[id] &&
    ["Facility", "Target", "Place", "Satellite", "Sensor"].includes(s.kind);
  modal(
    "Imported objects",
    sources
      .map(
        ([id, s]) =>
          "<details><summary>" +
          esc(s.name) +
          " · " +
          esc(s.kind) +
          (s.file.startsWith("https://ceos-capabilities.org/")
            ? doc.sensors[id]
              ? " · Ready for analysis"
              : " · Needs geometry"
            : "") +
          "</summary>" +
          facts(s) +
          (s.parent
            ? "<p>Source parent " +
              esc(
                doc.satellites[s.parent]?.name || doc.sources[s.parent]?.name,
              ) +
              "</p>"
            : "") +
          (actionable([id, s])
            ? '<button type="button" data-resolve="' +
              esc(id) +
              '">Define native ' +
              esc(s.kind.toLowerCase()) +
              "</button>"
            : "") +
          "</details>",
      )
      .join(""),
    finalStep?.label,
    finalStep?.finish,
    (root) => {
      for (const b of root.querySelectorAll("[data-resolve]"))
        b.onclick = () => {
          const id = b.dataset.resolve,
            s = doc.sources[id];
          const save = (group) => async (value) => {
            const next = structuredClone(doc);
            next[group][id] = value;
            next.sources[id].notes.push(
              "User defined a native replacement in Studio.",
            );
            await apply(next, id);
          };
          if (s.kind === "Satellite")
            satelliteForm({ name: s.name }, doc.interval, save("satellites"));
          else if (s.kind === "Sensor") {
            if (
              s.file.startsWith("https://ceos-capabilities.org/") &&
              doc.satellites[s.parent]
            ) {
              sensorForm(
                {
                  name: s.name,
                  mount: {
                    mode: "fixed",
                    half_angle_deg: "",
                    tilt_deg: "",
                    bearing_deg: "",
                    steering_limit_deg: 0,
                  },
                },
                s.parent,
                false,
                save("sensors"),
                doc.facilities,
              );
              return;
            }
            const parents = Object.entries({
              ...doc.facilities,
              ...doc.satellites,
            });
            if (
              s.parent &&
              !parents.some(([p]) => p === s.parent) &&
              ["Facility", "Place", "Target", "Satellite"].includes(
                doc.sources[s.parent]?.kind,
              )
            ) {
              modal(
                "Resolve sensor parent",
                "<p>Define " + esc(doc.sources[s.parent].name) + " first.</p>",
                "Back to imported objects",
                () => inventory(doc, apply, place, finalStep),
              );
              return;
            }
            modal(
              "Choose sensor platform",
              "<p>" +
                esc(s.notes.join(" ")) +
                '</p><label class="field">Parent platform<select required name="parent"><option value="">Choose a platform</option>' +
                parents
                  .map(
                    ([p, v]) =>
                      '<option value="' +
                      esc(p) +
                      '" ' +
                      (s.parent === p ? "selected" : "") +
                      ">" +
                      esc(v.name) +
                      "</option>",
                  )
                  .join("") +
                "</select></label>",
              "Define mount",
              (f) => {
                const parent = f.get("parent");
                const targets = doc.facilities[parent]
                  ? doc.satellites
                  : doc.facilities;
                if (s.target && !targets[s.target])
                  throw Error(
                    "Resolve the assigned tracking target and choose a compatible parent first.",
                  );
                const mount = {
                  mode: s.fields.Pointing === "Targeted" ? "tracking" : "fixed",
                  half_angle_deg: Number(
                    s.fields.ConeAngle || s.fields.SideToSideAngle || 20,
                  ),
                  tilt_deg: 0,
                  bearing_deg: 0,
                  steering_limit_deg: 180,
                  rectangle:
                    s.fields.Pattern === "Rectangular"
                      ? {
                          vertical_half_angle_deg: Number(
                            s.fields.UpDownAngle || 10,
                          ),
                          roll_deg: 0,
                        }
                      : null,
                };
                sensorForm(
                  {
                    name: s.name,
                    mount,
                    target: s.target && targets[s.target] ? s.target : null,
                  },
                  parent,
                  !!doc.facilities[parent],
                  save("sensors"),
                  targets,
                );
              },
            );
          } else {
            const fields = s.fields;
            const loc =
              fields.DisplayAltRef === "Ellipsoid" &&
              fields.CentralBody === "Earth" &&
              ["EcfLatitude", "EcfLongitude", "EcfAltitude"].every((k) =>
                Number.isFinite(parseFloat(fields[k])),
              )
                ? {
                    latitude_deg: Number(fields.EcfLatitude),
                    longitude_deg: Number(fields.EcfLongitude),
                    ellipsoid_height_m: Number(fields.EcfAltitude),
                  }
                : undefined;
            facilityForm(
              { name: s.name, role: s.kind, location: loc },
              save("facilities"),
              place,
            );
          }
        };
    },
  );
}
