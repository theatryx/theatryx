import { $, esc, modal } from "./forms.js";

function changeTable(changes) {
  if (!changes.length) return "<p>No changes to executed pair configurations.</p>";
  function cell(value, unit) {
    const text = JSON.stringify(value);
    if (text.length > 120)
      return "<details><summary>View value</summary><pre>" + esc(text) + "</pre></details>";
    return esc(text + (unit ? " " + unit : ""));
  }
  const rows = changes.map((c) => {
    const pairs = c.pairs.map((p) => p.sensor + " → " + p.target).join(", ") || "All";
    return "<tr><th>" + esc(c.field) + "</th><td>" +
      (c.change === "added" ? "—" : cell(c.before, c.unit)) + "</td><td>" +
      (c.change === "removed" ? "—" : cell(c.after, c.unit)) + "</td><td>" +
      esc(pairs) + "</td></tr>";
  }).join("");
  return "<h3>Engineering changes</h3><div class=\"table-scroll\"><table>" +
    "<tr><th>Field</th><th>Baseline</th><th>Candidate</th><th>Affected pairs</th></tr>" +
    rows + "</table></div>";
}

export async function savedRuns(api, open) {
  const rows = await api("runs");
  if (!rows.length)
    return modal(
      "Saved runs",
      "<p>Run an observation analysis, then choose Save named run in its results.</p>",
      null,
      null,
    );
  const opts = rows
    .map(
      (r, i) =>
        '<option value="' +
        esc(r.id) +
        '">' +
        esc(r.name + " · " + r.scenario_name + " · " + r.created) +
        "</option>",
    )
    .join("");
  modal(
    "Saved runs",
    '<label class="field">Run<select name="candidate">' +
      opts +
      '</select></label><label class="field">Compare with baseline<select name="baseline"><option value="">Open without comparison</option>' +
      opts +
      "</select></label>",
    "View results",
    async (f) => {
      const candidate = f.get("candidate"),
        baseline = f.get("baseline");
      const report = await api("runs/" + candidate);
      if (baseline) {
        const diff = await api("compare", { baseline, candidate });
        const targets = diff.result.steps.compare.output.targets;
        const table = Object.entries(targets)
          .map(
            ([id, c]) =>
              "<tr><th>" +
              esc(
                (
                  report.scenario.facilities[id] ||
                  report.scenario.satellites[id]
                )?.name || id,
              ) +
              "</th>" +
              (c
                ? "<td>" +
                  c.gained_seconds.toFixed(2) +
                  "</td><td>" +
                  c.lost_seconds.toFixed(2) +
                  "</td><td>" +
                  c.net_seconds.toFixed(2) +
                  "</td>"
                : '<td colspan="3">No matched data</td>') +
              "</tr>",
          )
          .join("");
        modal(
          "Coverage comparison",
          diff.warnings.map((msg) => '<p class="warn">' + esc(msg) + "</p>").join("") +
          diff.resolution_comparison.map((r) =>
            '<p class="' + (r.windows_changed ? 'warn' : '') + '">' +
            esc(r.sensor + " → " + r.target) + " · Search " +
            r.baseline_step_s + " to " + r.candidate_step_s + " s · Windows " +
            r.baseline_windows + " to " + r.candidate_windows +
            (r.windows_changed ? " · Review changed windows" : " · Same detected windows") +
            "</p>").join("") +
          "<p>" +
            esc(diff.interval.start) +
            " to " +
            esc(diff.interval.end) +
            "</p><table><tr><th>Target</th><th>Gained (s)</th><th>Lost (s)</th><th>Net (s)</th></tr>" +
            table +
            " </table>" + changeTable(diff.engineering_changes) +
            "<p>Changed literal inputs · " +
            esc(diff.changed_inputs.join(", ") || "None") +
            "</p><p>Analysis or pair settings changed · " +
            (diff.changed_settings ? "Yes" : "No") +
            "<br>Software environment changed · " +
            (diff.environment_changed ? "Yes" : "No") +
            "</p>",
          null,
          null,
        );
      } else open(report, candidate);
    },
  );
}

export function coverageHtml(report, stale) {
  const s = report.scenario;
  return (
    "<section><h3>Coverage by observed object</h3>" +
    Object.entries(report.coverage.steps.coverage.output.targets)
      .map(([id, c]) => {
        const name = esc((s.facilities[id] || s.satellites[id]).name);
        if (!c) return "<p>" + name + " · No evaluated pair</p>";
        return (
          "<details><summary>" +
          name +
          " · " +
          c.percent.toFixed(2) +
          "% covered · " +
          c.covered_seconds.toFixed(1) +
          ' s</summary><p data-next="' +
          esc(id) +
          '"></p><p>Longest gap ' +
          c.longest_gap_seconds.toFixed(1) +
          " s</p>" +
          c.gaps
            .map(
              (g) =>
                '<button class="link" data-gap="' +
                esc(g.start) +
                '" ' +
                (stale ? "disabled" : "") +
                ">" +
                esc(g.start) +
                " to " +
                esc(g.end) +
                "</button>",
            )
            .join(" ") +
          "</details>"
        );
      })
      .join("") +
    "</section>"
  );
}

export function nextWindows(report, now) {
  if (!report?.coverage) return;
  const a = report.scenario.analyses[report.analysis_id],
    span = a.interval || report.scenario.interval;
  const targets = report.coverage.steps.coverage.output.targets;
  for (const node of document.querySelectorAll("[data-next]")) {
    const windows = targets[node.dataset.next]?.covered || [];
    if (now < Date.parse(span.start) || now > Date.parse(span.end)) {
      node.textContent = "Playback is outside the run interval.";
      continue;
    }
    const w = windows.find((w) => now < Date.parse(w.end));
    node.textContent = w
      ? Date.parse(w.start) <= now
        ? "Covered until " + w.end
        : "Next opportunity " + w.start
      : "No further opportunity in this run.";
  }
}

export function runActions(id) {
  if (!id) return '<button id="save-run">Save named run</button>';
  return ["csv", "html", "zip"]
    .map(
      (k) =>
        '<a download="study.' +
        k +
        '" href="/api/exports/' +
        esc(id) +
        "/" +
        k +
        '">' +
        { csv: "Window CSV", html: "HTML report", zip: "Study bundle" }[k] +
        "</a>",
    )
    .join(" ");
}
