import { $, esc, modal } from "./forms.js";

const field = (label, inner) =>
  '<label class="field">' + label + inner + "</label>";
const option = (value, label) =>
  '<option value="' + esc(value) + '">' + esc(label) + "</option>";
const idOf = (row) => Number(row.orbit.record.NORAD_CAT_ID);
const nameOf = (row) => row.orbit.record.OBJECT_NAME || "NORAD " + idOf(row);
const epochOf = (row) => row.orbit.record.EPOCH.replace(/Z?$/, "Z");

// Ignore a completed lookup if the user has left its dialog.
function task(button, fn) {
  button.onclick = async () => {
    button.disabled = true;
    $("form-error").textContent = "";
    try {
      await fn(() => button.isConnected && $("dialog").open);
    } catch (e) {
      if (button.isConnected) $("form-error").textContent = e.message;
    } finally {
      button.disabled = false;
    }
  };
}

export function catalogForm(doc, api, apply) {
  const selected = new Map();
  let preview,
    filter = "",
    page = 0;
  function search() {
    modal(
      "Add from catalog",
      field(
        "Search satellites by",
        '<select name="kind" aria-label="Search by">' +
          option("NAME", "Satellite name") +
          option("CATNR", "NORAD ID") +
          option("GROUP", "Catalog group") +
          "</select>",
      ) +
        field(
          "Search term",
          '<input name="query" required maxlength="120" placeholder="e.g. LANDSAT">',
        ) +
        '<small id="catalog-hint"></small>',
      "Search",
      async (f) => {
        const input = $("form").elements.query;
        const result = await api("catalog/search", {
          scenario: doc,
          kind: f.get("kind"),
          query: f.get("query"),
        });
        if (!input.isConnected || !$("dialog").open) return;
        preview = result;
        selected.clear();
        page = 0;
        filter = "";
        review();
      },
      (form) => {
        form.elements.kind.onchange = () => {
          $("catalog-hint").textContent =
            form.elements.kind.value === "GROUP"
              ? "Enter a CelesTrak group such as stations, weather, or resource."
              : "";
        };
      },
    );
  }
  function review() {
    modal(
      "Review catalog satellites",
      "<p>" +
        esc(preview.status) +
        " · Retrieved " +
        esc(preview.retrieved) +
        "<br>Scenario starts " +
        esc(doc.interval.start) +
        "</p>" +
        field(
          "Filter results",
          '<input id="catalog-filter" value="' + esc(filter) + '">',
        ) +
        '<button type="button" id="all">Select all filtered</button> <button type="button" id="clear">Clear selection</button>' +
        '<div id="catalog-rows"></div><button type="button" id="prev">Previous</button> <button type="button" id="next">Next</button>' +
        '<p id="catalog-count" aria-live="polite"></p><button type="button" id="again">New search</button>',
      "Apply selection",
      async () => {
        const node = $("catalog-count");
        const result = await api("catalog/apply", {
          scenario: doc,
          selections: [...selected.values()],
          group: preview.group,
        });
        if (node.isConnected && $("dialog").open) await apply(result);
      },
      () => {
        const choose = (row) => {
          if (!selected.has(idOf(row)))
            selected.set(idOf(row), {
              orbit: row.orbit,
              instruments: [],
              action: "keep",
              target: row.matches.length === 1 ? row.matches[0] : null,
            });
        };
        function render() {
          const rows = preview.rows.filter((r) =>
            (nameOf(r) + " " + idOf(r))
              .toLowerCase()
              .includes(filter.toLowerCase()),
          );
          const slice = rows.slice(page * 30, (page + 1) * 30);
          $("catalog-rows").replaceChildren();
          for (const row of slice) {
            const id = idOf(row),
              choice = selected.get(id),
              el = document.createElement("fieldset");
            const offsets = [doc.interval.start, doc.interval.end].map((t) =>
              ((Date.parse(t) - Date.parse(epochOf(row))) / 86400000).toFixed(3),
            );
            el.innerHTML =
              '<label class="check"><input type="checkbox" ' +
              (choice ? "checked" : "") +
              "> " +
              esc(nameOf(row)) +
              "</label><small>NORAD " +
              id +
              " · Epoch " +
              esc(epochOf(row)) +
              " · " +
              "Scenario minus epoch (days) " + offsets.join(" to ") +
              " · Review orbit age and maneuvers" +
              (row.matches.length ? " · Already in scenario" : "") +
              "</small>";
            el.querySelector("input").onchange = (e) => {
              if (e.target.checked) choose(row);
              else selected.delete(id);
              render();
            };
            if (choice) {
              if (row.matches.length > 1) {
                const sel = document.createElement("select");
                sel.setAttribute("aria-label", "Existing satellite");
                sel.innerHTML =
                  option("", "Choose existing satellite") +
                  row.matches
                    .map((k) =>
                      option(k, doc.satellites[k].name + " (" + k + ")"),
                    )
                    .join("");
                sel.value = choice.target || "";
                sel.onchange = () => {
                  choice.target = sel.value || null;
                  render();
                };
                el.append(sel);
              }
              if (row.matches.length) {
                const sel = document.createElement("select");
                sel.setAttribute("aria-label", "Orbit update");
                sel.innerHTML =
                  option("keep", "Keep current orbit") +
                  option("refresh", "Refresh orbit");
                sel.value = choice.action;
                sel.onchange = () => (choice.action = sel.value);
                el.append(sel);
              }
              const b = document.createElement("button");
              b.type = "button";
              b.textContent = "Find instruments";
              b.onclick = () => find(row, choice);
              el.append(b);
              if (choice.instruments.length)
                el.append(
                  document.createTextNode(
                    " " + choice.instruments.map((i) => i.name).join(", "),
                  ),
                );
            }
            $("catalog-rows").append(el);
          }
          const added = preview.rows.filter(
            (r) => selected.has(idOf(r)) && !r.matches.length,
          ).length;
          const room = 100 - Object.keys(doc.satellites).length;
          $("catalog-count").textContent =
            rows.length +
            " results · " +
            selected.size +
            " selected · " +
            added +
            " new satellites · " +
            room +
            " places available";
          $("prev").disabled = page === 0;
          $("next").disabled = (page + 1) * 30 >= rows.length;
          $("submit").disabled =
            !selected.size ||
            added > room ||
            preview.rows.some(
              (r) =>
                r.matches.length > 1 &&
                selected.has(idOf(r)) &&
                !selected.get(idOf(r)).target,
            );
          $("all").onclick = () => {
            rows.forEach(choose);
            render();
          };
        }
        $("catalog-filter").oninput = (e) => {
          filter = e.target.value;
          page = 0;
          render();
        };
        $("clear").onclick = () => {
          selected.clear();
          render();
        };
        $("prev").onclick = () => {
          page--;
          render();
        };
        $("next").onclick = () => {
          page++;
          render();
        };
        $("again").onclick = search;
        render();
      },
    );
  }
  function find(row, choice) {
    modal(
      "Find instruments for " + nameOf(row),
      field(
        "CEOS mission name or alias",
        '<input id="mission-name" value="' + esc(nameOf(row)) + '">',
      ) +
        '<button type="button" id="missions-search">Search missions</button><div id="missions"></div>' +
        '<button type="button" id="back">Back to satellites</button>',
      null,
      null,
      () => {
        $("back").onclick = review;
        task($("missions-search"), async (active) => {
          const rows = await api("catalog/missions", {
            query: $("mission-name").value,
          });
          if (!active()) return;
          $("missions").innerHTML = rows.length
            ? field(
                "Confirm the matching mission",
                '<select id="mission-id">' +
                  rows
                    .map((r) => option(r.id, r.name + " (" + r.id + ")"))
                    .join("") +
                  "</select>",
              ) +
              '<button type="button" id="confirm-mission">Show mission instruments</button>'
            : "<p>No match. Try another mission name.</p>";
          if (rows.length)
            task($("confirm-mission"), async (stillHere) => {
              const mission = Number($("mission-id").value);
              const record = await api("catalog/instruments", { mission });
              if (stillHere()) instruments(choice, mission, record);
            });
        });
        $("missions-search").click();
      },
    );
  }
  function instruments(choice, mission, record) {
    modal(
      "Choose instruments",
      "<p>CEOS edition " +
        esc(record.edition) +
        " · " +
        esc(record.status) +
        "</p>" +
        (record.instruments
          .map(
            (i) =>
              '<label class="check"><input name="inst" type="checkbox" value="' +
              Number(i.instrument_id) +
              '" ' +
              (choice.instruments.some((x) => x.instrument === i.instrument_id)
                ? "checked"
                : "") +
              ">" +
              esc(i.full_name) +
              "</label>",
          )
          .join("") || "<p>No instruments listed.</p>") +
        '<p>Instrument specifications will be saved. Define pointing and field of view in Imported objects to use a sensor in an analysis.</p><button type="button" id="back">Back to satellites</button>',
      "Use selected instruments",
      async (f) => {
        const back = $("back"),
          models = [];
        for (const id of f.getAll("inst")) {
          models.push(
            await api("catalog/instrument", {
              mission,
              instrument: Number(id),
            }),
          );
          if (!back.isConnected || !$("dialog").open) return;
        }
        choice.instruments = models;
        review();
      },
      () => {
        $("back").onclick = review;
      },
    );
  }
  search();
}
