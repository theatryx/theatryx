# Mission Results in Studio

Use **Explore trade** in Study setup to create a [version 3 trade definition](TRADES.md) from an ordinary study. The original study and legacy campaign workflow below retain their existing behavior.

## Choosing detail

Use Full for sample margins, position and relative geometry queries. Summary retains windows, coverage, gaps, resource traces, delivery records and decision evidence. The event solver uses the same settings in both modes. Missing series produce an undetermined requirement and cannot establish a ranking. A saved Summary snapshot cannot supply individual samples. Re-run the selected design or campaign trial in Full.

`run_analysis`, `run_study` and `campaign` accept keyword arguments `detail="full"` (default) or `detail="summary"`, `cancel` (a zero-argument predicate) and `progress` (a callback receiving phase, completed and total). Scenario run, plan and campaign and the study CLI accept `--detail`. Interrupt with Ctrl+C. In Studio the regional and robustness recipes open in Summary. Review the estimate in Study setup. Data Explorer displays 100 rows per page and exports the entire selected query.

Built-in studies retain **study v1**. Core 0.0.8 uses **study v2** only for [explicit post-delivery models](EXTENSIONS.md). [Engineering verification](FIDELITY.md) adds opt-in scenario and observation model 4. Existing scenario versions 1–3, observation settings and earlier mission documents retain their meanings. Use a new Studio library for evaluation. The case studies use synthetic inputs and illustrative targets. A successful check is conditional on the declared model.

## Walk through a decision

1. Open **Browse examples → Ground network expansion**. **Preview results** reads the packaged reference. **Run study** computes both designs and writes a new snapshot. **Open editable copy** supports a manual comparison with Study guide, pin and Compare. To assess an edited copy against the example baseline, use **Set up mission**.
2. Read **Summary**. In the three hours starting at 2025-01-01 00:00 UTC, the second station enables east_tracker at 40° N, 20° E. The longest gap falls from 90.995 to 73.624 min, leaving 6.376 min of headroom under 80 min. Coverage increases from 9.569% to 21.035% against 20%. Usable access rises from 17.225 to 37.863 min against 30 min. Combined passes increase from two to four. The 20.638 min of gained access replaces no prior access. This is geometric access. No collection, resource or delivery promise follows from this case.
3. **Requirements** shows the signed margin for each check. Choose **View coverage** to see the supporting rows. In **Performance**, compare individual and combined windows, cumulative time and gaps. Hover for UTC and select an event to load the corresponding scenario and map time. Opening a snapshot as a scenario creates an editable copy. Add, move, resize or remove panels and save a reusable dashboard. Plots sample long series to at most 1,000 rows per design and panel. Consult native data for extrema.
4. Open **Edit study**, change the blackout limit to 70 min, and run again. Neither design qualifies. **Saved studies** reopens the previous decision. Add a design from another saved scenario, the current editor or the inputs of a named run. Imported designs are recalculated using the study definition. Confirm matching object identities, UTC interval and design assumptions. **Save definition** downloads editable JSON. To reuse it, select **Load saved definition** in study setup.
5. In **Data Explorer**, select a dataset and any object filters. Pick columns, units, labels, grouping and a statistic, then **Preview**. The table pages through 100 rows at a time. Export includes the entire selection. Save queries with a name and optional favorite. Reusing a template name replaces the previous template of that kind in this library.
6. For a new mission, open any scenario and choose **Set up mission**. Run once to discover its outputs. In Data Explorer, reduce a numeric measure to one value per design, then choose **Add requirement** or **Add ranking goal**. Review the suggested limit and direction before running. Each change generates a new snapshot. Setup edits remain temporary until saved or run.

**Resources** shows schedule totals, task windows, resource histories, rejections and transfers when scheduling is present. Compare Competing requests, Power-constrained mission, Storage and Downlink station selection. The delivery example evaluates 60 MB by the modeled deadline at 00:10 UTC. The aircraft case trades longer visibility against worse sampling. Constellation revisit shows why more total access can leave the longest blackout unchanged.

**Trade studies** lists feasible ranks, blocking checks and campaign distributions. The randomized campaign revision 2 uses the ground tracker to make the station mask consequential. Eight uniform draws between 5° and 20° use seed 42. The target is at least 600 seconds in at least 50% of trials. The absolute mask draws replace the nominal masks, so both designs see the same distribution. These trials demonstrate sensitivity and reproducibility. They provide no empirical probability guarantee.

## Python and command line

Install Core with the studio extra. Add reports to enable optional writers. Example commands assume the environment is active. Choose new output paths.

```sh
theatryx study --example network --out network.json
theatryx data network.json --case 1
theatryx data network.json --case 1 --query selection.json --out windows.csv
theatryx data network.json --case 1 --out evidence.zip
theatryx study --file study.json --out rerun.json
```

Save this as selection.json to request the eastern station windows, with durations in minutes.

```json
{"provider":"windows","where":{"sensor":["east_tracker"]},"columns":["start","end","duration_s"],"units":{"duration_s":"min"},"aliases":{"duration_s":"minutes"}}
```

```python
from theatryx.studio import (
    DataQuery,
    example_study,
    export_study,
    list_providers,
    query_data,
    run_study,
)

run = run_study(example_study("network"))
print(run.conclusion, run.ranking)
case = run.cases[1]
print([p.name for p in list_providers(case) if p.rows])
query = DataQuery(provider="changes", units={"gained_seconds": "min"})
print(query_data(case, query)["rows"])
with open("gain.json", "xb") as output:
    output.write(export_study(run, "json", query, case=1))
```

## Data and decision conventions

- Core records pinned solver versions, environment, UTC interval, input digests, assumptions and limitations with each observation. See [studies](STUDIES.md) for motion, instrument, planner and resource conventions. The comparison package computes gained and lost access by set difference over target unions. Target keys match by ID. Boundary gaps count. Coverage is 100 times combined duration divided by interval duration.
- The registered studio.state_series v1 package uses the trajectory and motion functions at observation sample times. Positions in metres and local orientation basis vectors use ITRS. Coordinates use the WGS 84 ellipsoid. Relative vectors subtract observer from target. Velocity and range rate use finite differences with one-sided endpoints, so coarsely sampled maneuvers and route corners can be misleading. Values are estimates. No new propagation occurs on a provider query.
- Dataset fields come from stored evidence. Empty results can indicate unavailable modeling or no matching events. UTC filters include endpoints and retain complete overlapping windows. Native spacing is the default. Resampling interpolates numeric fields linearly within a series, using the short arc for longitude and azimuth. Other sample attributes may be missing between native points. Interpolation does not refine events or normalize axes. Station availability and resource histories retain their own event times. Decimal MB and GB are used. Column aliases do not change units.
- Arithmetic supports compatible addition and subtraction, multiplication, division, trailing sample means, running sums and trapezoidal integration per object series. A scalar offset is in the left field's units. Division by zero returns missing. Group statistics use population standard deviation, RMS, linear percentiles and sample fractions at or above a threshold. Duration above or below uses linear crossings, excluding a segment exactly on the threshold. Integrals use seconds. The calculator accepts structured operations only. Use a continuous native series for mission decisions.
- studio.requirements v1 evaluates full precision. A minimum uses actual minus limit, a maximum uses limit minus actual. Range uses the smaller margin and equality uses negative absolute error. Zero passes. Missing or contradictory evidence is undetermined. Any mandatory failure blocks feasibility. With no mandatory checks a design is unassessed. Advisory failures remain visible. Feasible designs with complete objective values are ranked lexicographically in the specified directions. Equal vectors tie. No implicit cost, weighting or engineering preference is added.
- Studies support up to ten designs and 6,000,000 total estimated evaluations and 200,000 retained sample rows, including campaigns. The local server also limits request size. Cancellation is checked at pair, time block, refinement, request and trial boundaries. Large datasets and exports use memory. The zipped evidence includes scenarios and the data retained for the selected mode. Review before sharing.

## Exports and reproduction

CSV offers delimiter and rounding controls. JSON includes the query, units, dataset descriptor and input digests. SVG and PNG plot a numeric field by row order. HTML is self-contained with expandable data and hover labels. PDF summarizes checks and the selected plot. Excel includes selection, results, units and evidence sheets. Parquet preserves typed values and JSON schema metadata. Spreadsheet-oriented output protects formula-like text. ZIP includes study.json (a complete result readable with StudyResult.model_validate_json), selected CSV, JSON and HTML plus requirements and windows by design. For an editable definition use Save definition.

The top export defaults to the selected design's coverage. Choose Data Explorer to target another provider or field. Install the optional reports extra for XLSX, Parquet, PDF and PNG. These writers use openpyxl, PyArrow, ReportLab and Pillow respectively, loaded on demand. No cloud services or remote assets are required. Regenerate packaged previews from this revision with `python tools/mission_previews.py` in an editable Studio installation. The preview timestamp records generation time. Compare inputs and unrounded metrics across installations.

### Interpreting filtered evidence

Data Explorer aggregates the matching rows. Requirements and goals require evidence for each selected target, platform, sensor and request. A missing ID makes a decision measurement undetermined. For a window count, the evaluated pair inventory can establish a genuine zero. An empty continuous series has no minimum, maximum or mean. Check the underlying rows and IDs before choosing a limit.

See [Engineering review](ENGINEERING.md) for the event timescale, command-line report attachment and version 2 export migration.
