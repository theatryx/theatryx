# Engineering review in Studio 0.0.8

The examples are synthetic. Use the same model versions, UTC interval, object identifiers and constraints when comparing alternatives. Keep a backup of the local library before upgrading.

## Start from a question

1. On **Home**, choose **Will another station reduce blackout?** If you already have a design, use **New scenario**, open a saved scenario or import a file. The direct editor retains the map, globe, undo, Explorer and resizable panels. At compact widths use the panel switcher. From the study heading, press Tab and activate **Go to workflow steps**. Move between steps with the arrow keys. In Analyze, Tab from the review to **Run this study**.
2. **Define** the question, requirements and ranking criteria. State a limit in the displayed unit. Use **Add a decision measure** for a common measure or **Data Explorer** for a filtered series. A requirement and goal can share a name only when both point to the same field and query, including conversions. Rename conflicting measures and rerun before using a historical comparison.
3. **Design** shows the baseline and alternative. In the network example the alternative enables the eastern station. Check the time span, mask, selected sensors and targets. In a trade, change one grid dimension at a time to isolate an effect. An editable definition records inputs. A local draft also retains partial form values. Wait for **Draft saved** before closing the browser. Recover or discard drafts under **Continue work**.
4. **Analyze** shows workload and settings. Full retains geometry samples. Summary supports windows, coverage, planning and delivery but omits individual samples, state and relative geometry. Cancel a run to leave earlier snapshots intact. To investigate no detections, inspect the evaluated pair, UTC span, sampled margins and event search spacing. A missing sensor cannot establish zero contacts.
5. **Results** shows the nominal answer. The example reduces the longest blackout from about 91.0 to 73.6 minutes against an 80-minute maximum. A positive margin is headroom. A negative margin misses the limit. Numbers are rounded for display. Open a requirement to trace its dataset. Inspect rejected tasks even when the remaining battery meets its minimum.
6. **Compare** alternatives. Pareto membership uses every enabled objective. The plot uses two coordinates and excludes missing coordinates. The table retains those designs. Choose a design and trial, record a reason, then replay it in Full to inspect its timeline. Reassessing a different limit reuses evidence and clears verification. Changes to inputs require recomputation.
7. **Verify** and inspect the signed margins, counts and scope below. An inconclusive comparison cannot justify a preferred design. The optional processing example at 345 seconds is sensitive to numerical settings. Its nominal deadline pass changes on finer grids.
8. **Report** opens the data and export controls. Apply a changed query before exporting. The preview is paged and export covers the entire selection. Use the evidence ZIP for a handoff. On another installation choose **Home → Open evidence**. Review the saved choice, trial, assumptions and verification before attempting replay.

## Inspect and change a design

Choose **Browse examples → Ground network expansion → Inspect architecture** or open **Design** from a question. Switch between Baseline and Alternative. Both have an eastern station and tracker. Only Alternative selects that tracker for the analysis. Use **Active only** to hide unused objects or open **Compare designs** and choose a changed input to inspect it.

- Select a platform on the map or in the list. Select an attached sensor for the pointing mode, target and limits. **Engineering** edits the platform or instrument profile, including power, storage, optics or radio settings as applicable. A missing profile means the capability has not been configured. The detector width and height angles are derived from the pixel count, pitch and focal length. The map previews geometry. Only a run evaluates contacts and constraints.
- Use **Duplicate design** before changing a baseline. Add a platform or attach a sensor, then select the analysis and choose **Edit analysis** to include the new objects. Deselect an object and resolve dependent sensors and requests before removing it. Undo and redo cover architecture edits within the current session. **Open full editor** supports advanced work such as route and source changes. Apply the edits there and choose **Return to study**. Save a definition to move the inputs to a different machine.
- In **Analyze**, review each design's active sensors and targets. An object can exist in a design and still be outside the measured scope. Use **Inspect inputs** on a failed check to examine the referenced object. A difference in inputs alone does not establish why a verdict changed.
- In a trade, review the controlled paths under **Assumptions and inputs**. **Inspect trial inputs** resolves one recorded trial and checks its input digest without replay or model execution. Compare the base value, the sampled or grid input and the resolved setting. **Create design from trial** starts a separate study. Return to the original comparison to inspect other trials.
- Previews and saved results open read-only. **Edit a copy** creates an editable definition. Rerun and verify before relying on changed inputs. The HTML, PDF and spreadsheet summaries list installed and selected sensors, settings and changes relative to the first design. Refer to the definition for full routes and large tables.

## Explain and test a failure

Run the network example. In **Results**, choose Baseline, **Pin baseline** and **Why did this fail?** Check Surveyor’s longest gap and adjacent contacts in UTC. The eastern tracker is installed but inactive. The 90.995 min blackout exceeds the 80 min limit by 10.995 min. The suggested experiment is a hypothesis.

Choose **Try a change**. Edit the analysis selection in the new design, add the eastern tracker and review the input differences and workload. Run explicitly. The copy should give 73.624 min and a positive margin of 6.376 min. At a 70 min limit, the same measurement fails. Changing the decision rule cannot improve a contact window.

Use **Compare** to inspect other measures, including access and passes. A blank delta means the evidence is missing or incompatible. When several inputs change, use another copy to isolate a factor. Record a selection and rationale separately from the computed verdict. A trade pin records the exact trial. Compare the same uncertainty draw to isolate a design change. Check joint compliance, domination and numerical refinement before retaining an option.

## Reuse equipment

- In **Design**, choose a site, spacecraft or sensor and select **Save to library**. Save a platform alone, its assembly with attached sensors, one sensor, or a configured capability profile. Record the source and limits of applicability. In the direct editor the same actions are under **Add platform**.
- Open **Equipment library** from Home to inspect, export or import a data-only JSON copy. From a working design, choose an entry, resolve any destination platform or tracking target, and decide whether to select the new sensors in the current analysis. Check the preview before applying. Undo reverses the insertion. Use a compatible destination with engineering enabled for profiles.
- A revision preserves the old values. Select the previous entry when saving, describe the change and explicitly review the update in each affected study. If a sensor has been renamed or removed, insert a new copy to keep existing references intact. A study carries its resolved values and source revision independently of the library.

For an optional team library, start Studio with an **existing** folder. For example, on Windows, substitute your own shared folder here.

~~~powershell
theatryx studio --team-library "\\\\server\\share\\Equipment"
~~~

Keep the Studio database, personal entries and drafts local. Only equipment you explicitly publish goes to the team folder. Anyone with appropriate filesystem write permissions can publish a revision immediately. Use a trusted folder with suitable access controls and backups. A checksum detects changed files but does not authenticate their author.

After a competing write, refresh and review the published revision before retrying. If the folder is unavailable, Studio can still use revisions previously cached on this computer. Save new work locally. Reconnect and choose **Publish a copy** to share it. There is no automatic synchronization. Review the complete contents before sharing, including coordinates and instrument settings.

## What verification establishes

The original grid and two refinements halve sample spacing, event search spacing and boundary tolerance at each step, subject to the engine minimum. Agreement is numerical stability within the stated scope. No field accuracy follows from it.

Set **Shortest relevant event** in seconds from the engineering question. The nominal search spacing and boundary tolerance must each be at most half this duration. This conservative screening rule cannot guarantee detection. Without a declared duration a decision with no detected contacts in its relevant pair set remains inconclusive. A stable comparison with detections and no declared timescale still cannot rule out shorter events.

Diagnostic checks isolate at most eight affected pairs across a verification. Each uses two grids displaced by half a step. The step is the smallest of one second, one quarter of the initial search spacing and half the requested event duration when supplied. Each grid has a 200,000-step budget. The report records skipped checks, counts and up to eight durations per grid. Probes never replace nominal results. When resolution is insufficient, shorten the span or refine the original settings and run again. Check changes in requirement verdicts, event counts, delivery completion and design order.

```sh
theatryx verify study.json --minimum-event-s 2 --out check.json
theatryx data study.json --verification check.json --out evidence.zip
theatryx trade verify trade.json --minimum-event-s 2 --out checked.json
theatryx trade replay checked.json --index 0 --detail full --out replay.json
```

In Python, pass `minimum_event_s=2` to `verify_study` or `verify_trade`. Pass the matching study report as `verification=report` to `export_study`. A trade verification returns a new snapshot. An unattached study export remains provisional. Install and explicitly enable the exact trusted model package when recomputing model-dependent studies. Evidence import never activates code.

## Reading and migrating exports

Use the evidence ZIP to carry pins, the engineer's rationale and the calculation snapshot together. Its manifest covers the versioned decision.json file. The calculation JSON alone preserves the original inputs and results. Review annotations live separately in Studio and do not change the calculation fingerprint. HTML, PDF and Excel include a decision summary. For long tables consult the ZIP for the complete comparisons and findings. Match optional model dependencies for replay. Inspection does not enable them.

Layout **2** changes newly generated decision exports. The study v1/v2 and trade v3 JSON snapshots are separate contracts. Older snapshots and historical downloads keep their original meanings. Recheck old decisions involving shared names, incomplete selections or absent events. The original bytes are evidence of what ran.

- CSV and Excel selection headers append the effective unit in brackets, for example `longest_gap_seconds [min]` after conversion. Read the declared unit before interpreting a number. Mixed measures carry a row unit. CSV and XLSX use optional requested rounding. Use the snapshot for full precision. A row marked `empty` describes an empty selection.
- Inspect `verification_status`, `grid_level`, `changed_verdicts`, `resolution`, `illustrative`, `fingerprint` and `definition_sha256` alongside the nominal status. An inconclusive nominal PASS is insufficient for acceptance. A changed verdict identifies the trial or design, requirement, level and margins. Level 0 is nominal, 1 is half step and 2 is quarter step.
- JSON uses machine field names plus a units map. Parquet stores the descriptor in the `theatryx` schema metadata. HTML, PDF and chart exports carry verification context. Charts summarize a series. Keep the source table and archive for audit.
- A study or trade ZIP includes a manifest of SHA-256 digests. Verify the fingerprint against a trusted copy separately. A digest detects changes and cannot identify an author. Legacy evidence without a manifest has only its original checks. Scenario run ZIPs remain a separate four-file format. Open their `scenario.yaml` in the direct editor.
- Studio accepts a raw study or trade snapshot or ZIP up to 64 MiB. ZIPs are limited to 128 members, 64 MiB per member and 256 MiB total expanded. Duplicate, encrypted or unsafe members are rejected. Ordinary requests retain their smaller limits. For files beyond these bounds use `StudyResult.model_validate_json(path.read_bytes())` or `TradeResult.model_validate_json(path.read_bytes())` in the SDK and replay a smaller selection.

## Local reproduction

Run `python -m pytest` in a development installation. Use `python -I verification/acceptance007.py OUTPUT` with Studio and reports installed to compare both interfaces and generate the screening evidence. With a separately reviewed processing example installed, `python -I verification/roundtrip007.py OUTPUT` exercises 1,000 trials, two refinements and restores into fresh libraries. Use a new output directory for a fresh calculation. `tests/workflow_browser.py` and `tests/trade_browser.py` accept `--python` pointing at the installed interpreter and `--channel msedge`. Pass `--architecture` to inspect the 22 previews and exercise design changes, map views, draft recovery and trial inspection. Add `--decisions --equipment` to the workflow test to exercise a pinned experiment, restored decision and shared folder in temporary storage. Pass `--zoom --capacity OUTPUT` to the workflow test to repeat both large transfers and Full replay at 200% zoom using the generated evidence. Tests use disposable local libraries.
