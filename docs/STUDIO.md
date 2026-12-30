# Theatryx Studio

### Scenario Explorer in the current development build

The resizable desktop Explorer stays beside the map and results. Use **All** for platforms and their attached sensors, **Sensors** for a list with parent platform names, and **Analyses** for configured inputs and compatible pairs. **Active only** shows membership in the active analysis, including sensor hosts. A configured input may have no compatible partner. In Analyses, select a pair to inspect the sensor and its target at the current playback time. Pair compatibility alone does not establish visibility.

Search by object name, ID, platform, sensor type or constellation. Search temporarily opens matching branches. Escape clears the search and Enter selects the first match. Use the arrows to navigate rows and groups, and F2 to rename an object. **•••** or right-click opens actions for that object. Locate on map centers the current view on the platform. Choose Reset view to return to the world view.

To evaluate an additional station, open Ground network expansion as an editable copy. Open the eastern tracker's actions and choose **Include sensor in active analysis**. Review the selection and apply the change. For several instruments, filter **Sensors** and add the matching sensors together. The review form preserves existing selections. Applied changes support Undo and Redo. Recompute the analysis to update results. Use **Copy analysis** on an analysis row to give a separate configuration its own name and inputs.

See [Engineering studies](STUDIES.md) for the offline library, model 3, motion profiles, payloads, planning, campaigns and limitations. The original workflow and models 1 and 2 remain available.

## Iterate on a study

Choose **Open example**. The toolbar identifies the active analysis even while you inspect another object. Expand **Setup** to check the effective UTC interval, model, pair selection and estimated work. **Configure** opens the analysis in **Properties**. Use the checkboxes or filter a long list and select the visible rows. Expand **Time and calculation settings** to change the interval or numerical resolution. Correct a blocked setup before running. An estimate within the limit does not guarantee valid trajectory data or a successful calculation.

Choose **Run analysis**, then **Pin as baseline**. Naming the run preserves its original inputs. Select **Atlantic field station** in the explorer, set the minimum elevation to 20° and choose **Apply changes**. Use **Revert** to abandon pending values. Applied edits enter undo history and draft recovery. **Save** updates the scenario in your library.

Run again without reselecting the analysis. **Compare** reports the coverage gained and lost on the common UTC interval. Inspect the previous and current values, input paths and affected pairs. Confirm the same native IDs identify the same targets. Changing the active analysis or opening another scenario clears the active pin. Use **Run history** to select a saved baseline again. Save interesting trials explicitly.

## Navigate the workspace

- **Windows** and **Gaps** each show a timeline with a sortable event table. Filter by pair or target. Choose a UTC entry to pause playback and inspect the geometry. A gap describes the union of opportunities for a target.
- Use **View** to hide Explorer or Properties independently and give the map more space. **Overview** shows coverage at the current playback time. **Geometry** shows sampled constraints and signed margins. A sample is a point in time, and event boundaries depend on the search model.
- **Compare** shows differences between runs. A pinned rerun computes the comparison automatically. Switch tabs at any time. Outdated results stay labeled, and their event links are disabled until the inputs match.
- Drag a divider or focus it and use the arrow keys. **Expand** uses the workspace for results and **Restore** brings back the map. Panel sizes and visibility are stored locally per library. **View → Reset layout** restores both panels and their original sizes without changing the results tab. **Set up mission** and **Mission Results** are available beside Planner and Variants.

## Studio workflows

Use **Import STK** to preview a study and create a native scenario or add objects to an existing one. Scenario format 2 carries import records, ground roles, additional trajectory types, sensor shapes and pinned Earth orientation. The editor also opens version 1 documents. **File** includes undo, redo and a local server stop action. Studio saves edits as recovery drafts in its local SQLite library. The library offers recovered work as a separate editable copy. [STK import guide](STUDIO_IMPORT.md)

- **Launch.** In the installed environment, run `theatryx studio --create-launcher DIRECTORY` once with an existing destination directory. Open the generated Windows command file, macOS command file or Linux desktop entry to start Studio. The launcher records the interpreter path. Moving or replacing that environment requires a new launcher. Some Linux desktops ask the user to trust a desktop entry before opening it.
- **Trajectories.** Choose a design orbit, paste two checksummed TLE lines, or import a CSV with the header `time_utc,x_m,y_m,z_m,vx_m_s,vy_m_s,vz_m_s`. CSV states use GCRS and UTC. Tabulated position and velocity interpolate linearly inside the supplied span. Sampling cadence and curvature affect accuracy. A TLE uses Vallado SGP4 with WGS-72, TEME and the GMST82/polar-motion transform to ITRS. A TLE's epoch and age matter, particularly near maneuvers. The Studio extra adds the MIT-licensed sgp4 2.25 distribution, which supplies reference vectors, binary wheels and an offline Python implementation. [SGP4 documentation](https://pypi.org/project/sgp4/2.25/) · [Astropy satellite frames](https://docs.astropy.org/en/stable/coordinates/satellites.html)
- **Earth orientation.** The default uses the installed final IERS B data. To use a newer observation or a prediction, choose **File → Earth orientation**. Preview the installed IERS A bulletin or select a local finals2000A file. Studio embeds the daily UTC MJD, UT1−UTC in seconds, polar X/Y motion in arcseconds, data status and source-file SHA-256 for the study interval. A prediction may change with the next bulletin. Extending the interval can require repinning. [Astropy IERS documentation](https://docs.astropy.org/en/stable/utils/iers.html)
- **Sensors.** A rectangular mount uses horizontal and vertical half-angles plus roll. Zero-roll horizontal points toward increasing bearing. Vertical points toward increasing tilt. Positive roll rotates horizontal toward vertical. Fixed-mode membership requires the ray to satisfy both angular bounds. A tracking sensor can follow a designated target. The 2D map and globe show the satellite field boundary intersected with the WGS 84 ellipsoid and the visible portion of the limb. The rendering samples each boundary at one-degree increments using the playback position. Small grazing arcs can fall between vertices. Facility masks and terrain are excluded from the footprint.
- **Coverage and comparison.** Each observed object gets the union of pair windows inside the analysis interval, covered seconds, percentage and all gaps including leading and trailing gaps. An unevaluated target has no coverage statistic. Click a gap to move playback. Sampled geometry includes signed elevation and sensor margins in degrees. A negative margin identifies a failed condition. A comparison matches native target IDs over the intersection of the two UTC intervals and reports gained and lost coverage separately.
- **Named runs.** Select **Save named run** on a result to preserve that calculation, including its inputs, model evidence and environment. Studio retains the 12 most recent unnamed browser results for naming. Saved runs persist independently of later edits. Open **Saved runs** to inspect or compare. Download a window CSV, an HTML summary or a ZIP containing both, the native scenario YAML and the full result JSON. To reproduce a bundle, extract its files, install the recorded software versions and run the analysis ID from `run.json`. [Verification notes](../verification/studio-import.md)

```shell
theatryx scenario run study.yaml --analysis opportunities --save-as Baseline
theatryx scenario runs
theatryx scenario compare BASELINE_ID CANDIDATE_ID
theatryx scenario export-run RUN_ID --format zip --output study.zip
```

Studio is a local browser editor for civilian observation studies. Follow the [0.0.3 installation instructions](../README.md#install-studio) or install the development checkout with `python -m pip install ".[studio]"`, activate that environment, and run `theatryx studio`. It opens the default browser and prints its loopback URL. Use `--no-browser` to open the URL yourself. The terminal running the server accepts Ctrl+C to stop it.

## Make a first study

1. Choose **Open example** and **Run analysis** to explore the coastal study. Its two sensor–object pairs illustrate both observing directions. Click a window to select the sensor and observed object at entry time. Switch between the 2D map and the WebGL 2 globe, or use the time slider to inspect another instant.
2. For a blank study, choose **Scenario library → New scenario**. Set a name and UTC interval. **+ Platform → Ground facility** accepts map placement or typed WGS 84 coordinates. **+ Platform → Satellite** supplies editable circular and elliptical presets. In the satellite form, altitude is perigee height above the WGS 84 equatorial radius.
3. Select a platform and choose **Add sensor**. Set the cone half-angle, mount tilt and bearing. Select **Ideal target tracking** to set a steering limit. Properties shows the mount’s parent. In the map the cone illustrates pointing, with its length chosen for display.
4. Choose **+ Analysis**, select observing sensors and observed platforms, and review the compatible pair count. Optionally set a shorter interval, sample spacing, event-search spacing and boundary tolerance. **Run analysis** produces a timeline, UTC window table and sampled geometry for every pair. Export the JSON record to retain a run.
5. **Save** or Ctrl/Cmd+S writes the current scenario to the local library. **File → Save As** makes a copy. **File → Export scenario** downloads portable YAML, and **Import file** opens a copy for editing. Apply changes in an object form before saving the scenario. Empty scenarios and analyses with incomplete selections can be saved. A stale revision prompts the user to save a copy or reopen.

The default library is a SQLite database in `~/.theatryx/studio`. Select another folder with `theatryx studio --library DIRECTORY`. Files contain scenario inputs and saved analysis definitions. A result export additionally captures the scenario snapshot, pair IDs, parameters, input hashes, package versions, IERS table hash and numerical outputs. A sensor tracks each selected object independently. Overlapping windows describe opportunities for each pair. Scheduling, slew time and capacity require additional models.

## Satellite constellations

### Import real satellites and instruments

If CelesTrak cannot be reached and there is no cached response, name and NORAD ID searches use the public SatNOGS DB TLE catalog. Studio identifies the fallback in the results and saves the original TLE, upstream source, epoch and retrieval time. SatNOGS coverage is a subset of orbiting objects. Named CelesTrak groups still require CelesTrak or a cached response. [SatNOGS DB data and attribution](https://db.satnogs.org/about/)

Choose **＋ Platform → Add from catalog** and search CelesTrak by satellite name, NORAD ID, or group (for example, `resource`). Filter results, check individual rows or select all filtered rows, and compare the UTC element epoch with your scenario dates. The 100-satellite preview limit includes existing satellites. A matching NORAD ID defaults to keeping the current orbit. Explicit refresh preserves the local ID, name, sensor mounts and analysis bindings. Group imports assign new members to that group.

When sharing a scenario, keep the [catalog credits](../THIRD_PARTY.md) with its imported data. New SatNOGS orbit records and CEOS instrument notes include license links and describe the conversion. Previously saved records retain their original credits. Check older exports before sharing them.

**Find instruments** searches CEOS mission names and aliases. Confirm the spacecraft, choose instruments and apply the selection. **Imported objects** shows published properties and units, source edition, attribution and geometry status. Choose **Define native sensor** to supply the half-angle and pointing used by Studio. Published swath and spatial resolution describe different quantities. Instrument specifications describe capabilities. Time-specific tasking and acquisition records require additional data.

Scenario format 2 stores the original GP JSON record, source query and UTC retrieval time. The provider's omitted Earth/TEME/UTC/SGP4 constants follow its GP specification. SGP4 uses WGS-72 and the existing TEME to ITRS transformation for playback and observation analysis. The full catalog ID is preserved separately from SGP4's internal bookkeeping field. Predictions depend on time since the element epoch and maneuvers. Only a submitted catalog lookup contacts the providers. Identical orbit queries reuse a two-hour local cache, and failed downloads can return a dated offline copy. Saved scenarios run independently of the cache. [CelesTrak GP specification](https://celestrak.org/NORAD/documentation/gp-data-formats.php) · [CEOS MIM Database and attribution](https://ceos-capabilities.org/api)

The SDK exposes `Catalog(directory).search(kind, query, scenario)`, `missions(query)`, `instruments(mission)`, `instrument(mission, instrument)`, and `apply_catalog(scenario, selections, group=None)`. For the CLI:

```shell
theatryx scenario catalog search CATNR 39084 --scenario study.yaml
theatryx scenario catalog missions "Landsat 8"
theatryx scenario catalog instruments 547
theatryx scenario catalog instrument 547 897
theatryx scenario catalog apply study.yaml selections.json --output imported.yaml
```

The selection file is a JSON array. Each entry contains the returned `orbit`, optionally `action` (`keep` or `refresh`), an existing local satellite ID in `target` for ambiguous matches, and an `instruments` array of confirmed instrument detail responses. Applying it creates a new scenario file.

### Generate a design constellation

Choose **＋ Platform → Satellite constellation**. Enter a name, the number of orbital planes and satellites per plane. Choose a circular altitude and inclination. **Phasing and epoch** sets the interplane offset, first ascending node, first argument of latitude and UTC epoch. The optional nadir sensor adds a separate fixed conical sensor to each satellite. **Add constellation** applies the whole layout in one undoable edit.

Expand the constellation in the explorer to edit any member or its sensor. In an observation analysis, click the constellation button under **Observing sensors** or **Observed platforms** to select its current members together. Clicking it again clears that selection. Saved analyses record the individual IDs. Each scenario preview supports up to 100 satellites including existing platforms.

The registered model `studio.walker_layout` version `1` generates GCRS circular elements at a common UTC epoch. Altitude is in kilometres above the WGS 84 equatorial radius. For zero-based plane index *p* and slot index *s*, with *P* planes and *S* satellites per plane, ascending node is the initial node plus *p* × spread / *P*. Spread is 360° for Delta and 180° for Star. Argument of latitude is the initial angle plus *s* × 360° / *S* + *p* × *F* × 360° / (*P* × *S*). Both angles wrap at 360°. The integer phasing factor *F* ranges from zero through *P* − 1. With argument of periapsis fixed at zero, mean anomaly represents argument of latitude for these circular designs. The layout specifies ideal initial elements. Later positions follow Studio’s two-body model, and coverage depends on the selected sensors, targets and event-search settings. [Ansys Walker conventions and 35/5/3 reference](https://help.agi.com/stk/12.10.0/Content/stk/tools-12.htm) · [WGS 84 ellipsoid](https://epsg.io/7030-ellipsoid)

For example, this command adds 12 satellites with a 20° half-angle sensor on each. The epoch defaults to the scenario start and the first node and argument of latitude default to zero. The output is a new file.

```shell
theatryx scenario add-constellation study.scenario.yaml --output fleet.yaml --name Survey --pattern delta --planes 3 --per-plane 4 --phasing 1 --altitude-km 600 --inclination-deg 52 --sensor-half-angle-deg 20
```

The SDK exposes `WalkerDesign` and `add_constellation(scenario, name, design, sensor_half_angle_deg=20)` from `theatryx.studio`. Omit the sensor argument to create satellites alone. Saving the returned scenario preserves the individual orbits and group membership.

## SDK and CLI

```shell
theatryx scenario run study.scenario.yaml --analysis opportunities
```

```python
from theatryx.studio import load_scenario, run_analysis

scenario = load_scenario("study.scenario.yaml")
record = run_analysis(scenario, "opportunities")
for key, pair in record["pairs"].items():
    print(pair, record["result"]["steps"][key]["output"]["windows"])
```

The analysis ID is the key in the exported document's `analyses` mapping and appears in the result as `analysis_id`. Display names can be changed independently. The bounded YAML reader checks the document format, model version, IDs, references and units. The adapter creates one pinned observation step per compatible pair and explicitly registers the Studio capabilities. Version 1 design-orbit documents use `studio.observation`. Version 2 uses `studio.source_observation` with explicit trajectory and Earth-orientation inputs. The browser obtains preview paths through the registered `studio.trajectory` package. Core compiles ordinary mission format 1 in both paths. The local HTTP service serves installed assets and exchanges documents with its own browser origin.

## Model 1 and applicability

- **Orbit.** The synthetic satellite follows an unperturbed bound two-body orbit. Inputs are semimajor axis in kilometres, eccentricity below 0.95, inclination, ascending node, argument of periapsis, mean anomaly in degrees, and a UTC epoch. The axes are geocentric celestial (GCRS). The calculation advances mean anomaly by `sqrt(GM/a³) × elapsed TAI seconds`, solves Kepler's equation, and rotates the perifocal coordinates into the specified axes. Distances in the calculation are metres. WGS 84 supplies the equatorial radius, flattening and gravitational constant. Perigee must exceed the equatorial radius. Presets are hypothetical initial conditions. Atmospheric drag, nonspherical gravity and perturbations are omitted. [NAIF conic elements](https://naif.jpl.nasa.gov/pub/naif/toolkit_docs/C/cspice/conics_c.html) · [WGS 84 constants](https://earth-info.nga.mil/?dir=wgs84&action=wgs84)
- **Time and frames.** ERFA's `c2t06a` applies the IAU 2006/2000A celestial-to-terrestrial rotation using TT, UT1 and polar motion. The installed IERS B C04 table provides final Earth-orientation values. The model omits observed celestial pole offsets and subdaily tides. Facility geodetic coordinates use WGS 84, treated as aligned with the terrestrial realization at design-study accuracy. Exact station realization, motion and epoch would matter for precision applications. Use UTC from 1972-01-01 up to 2026-11-06, exclusive, with the pinned table. Split intervals that span a leap second. [ERFA rotation](https://github.com/liberfa/erfa/blob/master/src/c2t06a.c) · [IERS conventions](https://iers-conventions.obspm.fr/content/chapter5/icc5.pdf) · [Astropy IERS data](https://docs.astropy.org/en/stable/utils/iers.html)
- **Observation.** A facility is a point on or above the ellipsoid. Both directions require elevation to meet its inclusive, nonnegative mask. This keeps the ray above the facility's tangent plane. At a facility, tilt is measured from ellipsoid-normal up and bearing from north toward east. At a satellite, tilt is measured from geocentric nadir and bearing from the prograde transverse direction toward orbit normal. A fixed cone accepts a point within its half-angle. Ideal tracking centers the point whenever the required mount offset fits its steering limit. At saturation the displayed off-axis angle is the remaining angular separation. Success requires centered tracking in this mode. The smaller angular margin identifies the limiting constraint. Terrain, atmosphere, target extent, illumination, detection probability and RF performance are outside the model. [Local tangent geometry](VALIDATION.md#sampled-elevation)
- **Events.** The solver checks the combined signed angular margin at the configured search spacing and both interval endpoints, then bisects detected sign changes to the requested tolerance. Samples use their own spacing. A short window or gap entirely between event checks, or grazing contact without a sign change, can be missed. Narrow the search spacing for the shortest event of interest. Boundary tolerance measures numerical refinement only. Physical pointing, orbital uncertainty and decision-specific margins have not been characterized. [Orekit field-of-view detector guidance](https://www.orekit.org/site-orekit-13.1.4/apidocs/org/orekit/propagation/events/FieldOfViewDetector.html)
- **Playback.** Display positions interpolate a finite Earth-fixed trajectory and include both endpoints. The analysis evaluates the orbit directly at check times and boundary refinements. Full allows 250,000 estimated evaluations and 200,000 retained samples. Summary allows 3,000,000 estimated evaluations. Each individual grid allows up to 200,000 steps and an analysis can have up to 2,000 compatible pairs. Timed profiles add checks. Each compatible pair counts the interval duration divided by the sample step, plus the duration divided by the search step, plus four. The estimate guards the size of the request. Actual work depends on event refinement. Reduce pairs or shorten the interval first. Increasing either step can hide short events. The browser and CLI report the same limit as the SDK error `analysis_size`.

## Dependencies and verification

Astropy (BSD-3-Clause), NumPy (BSD-3-Clause), PyERFA (BSD-3-Clause) and astropy-iers-data (BSD-3-Clause distribution, IERS source data) are optional Studio dependencies. They supply leap-second handling, tabulated Earth orientation, vectorized calculations and the standard Earth rotation implementation. They require a larger install with platform-specific numerical wheels. The installed runtime uses local data. The development-only independent reference uses Orekit 13.1.9 through orekit-jpype 13.1.9.1 and a JDK. Users do not need Java or Node.js to run Studio. [Astropy data distribution](https://github.com/astropy/astropy-iers-data) · [Orekit](https://www.orekit.org/)

The wheel includes a 5.3 MiB compressed CesiumJS 1.129.0 asset bundle with Natural Earth imagery, original licenses and third-party notices. The 2D canvas uses the same local imagery as the globe. The main wheel carries these static bytes for an offline installation. Scientific dependencies are resolved only when the Studio extra is selected. The maintainer script verifies the npm archive's SHA-512 integrity before reconstructing the bundle. [CesiumJS](https://github.com/CesiumGS/cesium/tree/1.129) · [Natural Earth terms](https://www.naturalearthdata.com/about/terms-of-use/)

The checked-in Orekit fixtures contain terrestrial positions and independently detected intervals for circular and elliptical orbits, both mount frames and both pointing modes. Orekit uses its own Keplerian propagator, IERS 2010 frames, elevation and field-of-view event detectors with a 5 s search and 10 µs root tolerance. Both implementations use the same measured Earth-orientation series. The tests require position-vector residuals below 0.1 m and boundary differences below 0.1 s in these cases. Analytical apsides, clipped and empty windows, an event between display samples, leap seconds, unsupported dates and malformed references are also exercised. The fixtures verify numerical implementation for these cases. Measured facility or spacecraft observations would be needed for physical validation.

Regenerate the fixture with the pinned IERS distribution, `orekit-jpype==13.1.9.1`, and a configured JDK. Run `python verification/studio_reference.py` and compare its JSON to `tests/fixtures/studio-orekit.json`. Browser acceptance uses Playwright. Run `python tests/studio_browser.py --python PATH_TO_INSTALLED_PYTHON --channel msedge` on Windows with Edge, or select Chromium with the Playwright browser installed. It exercises the installed CLI, authoring, file interchange, playback, multiple pairs and an external-network block.

## Review a comparison and refine an observation

In **Saved runs**, select a candidate and a baseline. The comparison matches executed pairs by sensor and target IDs. It lists the before and after values, units where given by field suffix, and affected pairs for changed settings, bindings and named inputs. A mask change appears under the pair parameters even if the underlying station coordinates stayed fixed. Treat matching IDs across unrelated studies with care. The changed literal input list covers hashed mission inputs only. The CLI command `theatryx scenario compare BASELINE_ID CANDIDATE_ID` returns the same `engineering_changes` and warning records.

**Scenario settings → Observation model** selects the pinned event calculation. Both versions use the same geometric margins, endpoint checks and bisection. Model 1 retains the original event grid. Model 2 also searches at every output sample time by taking the sorted union of the two grids. In a YAML document set `model_version: "2"` explicitly, or use `studio_registry("2")` when executing observation steps directly. The scenario format and playback package versions are independent. Switching the model applies to all analyses in that scenario. Existing scenarios keep their selection.

A new run warns when sampled visibility contradicts its detected windows beyond the boundary tolerance. Check the result JSON, Studio results or HTML report before interpreting coverage. Old saved results and previously downloaded reports are unchanged. A CSV contains detected windows alone and cannot establish completeness. A model 2 window no longer than twice the root tolerance prompts review for a possible grazing contact. This is a numerical review trigger, not a bound on physical accuracy.

For a resolution check save a baseline and repeat with a smaller search step. Keep the model, interval, sample cadence, tolerance, environment and other settings fixed. The comparison then includes `resolution_comparison` with both window counts per pair and flags any change in the detected windows. Repeat with finer spacing and review gained and lost coverage and the actual boundaries against your requirement. Agreement between grids cannot exclude events between checks.

The catalog preview reports the scenario start and end minus the GP element epoch. Before analysis, select any GP or TLE satellite in the explorer to check both offsets in its inspector. The local service uses the same epoch parser as the analysis even when the map cannot display the orbit. For both GP and TLE runs, `orbit_evidence` uses the effective analysis interval. A negative value is backward propagation. These offsets use UTC calendar days of 86,400 nominal seconds for display, with leap-second labels excluded. The installed SGP4 parser supplies the TLE epoch. These offsets describe time separation only. Check maneuvers, data provenance and orbit suitability for the study. No universal TLE age threshold is assumed. The run identifies each selected trajectory model, its assumptions and limitations. The tracking inspector shows the steering limit used for ideal centered tracking.

The regression in `tests/test_studio_events.py` uses the first ten minutes of the coastal case, a stationary telescope, a 59.7° facility mask, one-second samples, a 20 s search step and 0.1 s root tolerance. Model 1 detects zero windows despite nine positive samples. Model 2 detects one 8.5625 s interval in the reference environment. This demonstrates a numerical sampling effect. Independent synthetic rays with known horizon crossings test a short gap and a short pass.

### Interrupted startup

Keep the local server running. If an application module fails to download during startup, Studio can reload once before editing is enabled. A read request interrupted in transit can retry once. If the startup message remains, reload the tab manually. Saves are never automatically replayed. If the response to a save is lost, check the library for the saved revision before trying again.
