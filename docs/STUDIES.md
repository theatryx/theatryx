# Studio engineering studies

Open the [advanced trade exercises](TRADES.md) separately for structured grids, uncertainty, Pareto alternatives and decision verification.

Core includes 22 offline synthetic studies plus [engineering fidelity examples](FIDELITY.md) for image readiness and regional sizing. Try [ground processing](EXTENSIONS.md) as a separate optional extension of Downlink station selection. Existing Studio studies retain their selected calculation. Use a new library for development work. Use matching scenario and observation versions 3 or 4 for engineering settings. [Model 4 and verification](FIDELITY.md) are opt-in. Keep a copy of the original before saving an upgrade.

## One-day studies

Use **Browse examples** and search for an example title. Review its requirements, run it locally and open **Mission Results**. These are illustrative exercises at 60 s sample spacing, 20 s event searches and 0.1 s boundary tolerance on 1 January 2025 UTC. The sites share a synthetic latitude and are equally spaced in longitude. Short contacts can still be missed.

| Example | Investigation |
| --- | --- |
| Constellation Coverage Study | Compare 20° and 35° nadir cones on 35 spacecraft. Check the longest gap against six hours using the union of all contacts. |
| Regional Network Optimization | Each of 24 spacecraft has 19 observation channels and one radio link, giving 480 pairs. Check whether 48 one-minute, 60 MB collections reach site 0 by midnight. Compare rejected requests against minimum charge and peak storage. Use the editable copy and Study guide to test larger batteries and storage. |
| Mission Robustness Campaign | Each of five spacecraft has six observation channels and one radio link. Seed 42 varies the receiving mask, first spacecraft charge and first radio rate over 25 trials. Require five complete deliveries in 80% of trials. Inspect the distribution in Trade studies and replay one trial. |

```shell
theatryx study --example constellation35 --out coverage.json
theatryx study --example regional480 --detail summary --out regional.json
theatryx study --example robustness25 --detail summary --out campaign.json
theatryx study --replay campaign.json --case 0 --variant 3 --out trial.json
```

Replay indexes start at zero. Choose a new output file. The saved resolved scenario, analysis and planning goal drive replay. Changes to the installed software can change results. Compare the recorded versions and hashes. A rejected request counts as an engineering outcome. A simulation error is recorded separately and excluded from metric percentiles.

## Run a study

1. In **Scenario library → Browse examples**, search for a question or filter by platform and type. Open an editable copy.
2. In **Setup**, review the interval, sensor pairs, model and workload. Run the analysis and pin the result as a baseline.
3. Open **Study guide** to inspect the proposed edit. Apply it, run again and review **Compare**. Changes are undoable. If you already edited the affected fields, open a fresh copy.
4. In **Geometry**, click a time to inspect the signed margins of a model 3 sample. Negative values indicate failed conditions. The display separates geometric windows and usable opportunities. Compare like units. The first failed check has no special priority.
5. Use **Planner** to assign requests and **Variants** to explore a range of inputs. Export their results separately. The named observation run records the study and its observations. The plan export adds the policy, placement decisions, resources and delivery results.

| Start here | Studies |
| --- | --- |
| Learn observation analysis | First observation, Camera field of view, A missed short pass |
| Compare networks | Elevation mask, Ground network expansion, Constellation revisit |
| Check a payload | Agile imaging, Optical payload selection, Directional obstruction |
| Study motion | Airborne survey, Maritime observation, Mobile ground tracker, Spacecraft crosslink, Vehicle contact |
| Plan a mission | Competing requests, Power-constrained mission, Storage-constrained mission, Downlink station selection |
| Explore variability | Randomized mission campaign |

The first six recipes use the coastal study, a generated Walker Delta layout and the historical models. The other examples use explicit engineering settings. The example index provides a stable ID, revision, analysis ID, suggested change and expected behavior. Check calculated values in the run. A copied scenario is standalone.

## Authoring and evidence

Choose **Platform** for synthetic presets, catalog and imported orbits, Walker Delta and Star layouts, or mobile platforms. Select a platform to add a sensor. Use **Copy sensor** to make independently editable copies on the chosen platforms. Include the copies in an analysis. The **Engineering** button on each object opens its limits, resources or payload configuration. Leave optional limits blank to disable them. A platform and a mounted instrument may each have multiple operating periods. All applicable periods must overlap.

The native scenario keeps the facility ID and a nominal first location for a mobile platform. Its engineering profile carries the route used by the solver. Playback evaluates an interpolated route at the display clock. Static stations and point targets retain WGS 84 geodetic coordinates. UTC values end in Z. Enter headerless CSV in the field order shown in the editor.

- Routes use UTC, latitude and longitude in degrees, and ellipsoidal height in metres. Keep each local segment within five degrees per coordinate and away from the poles. Latitude, shortest unwrapped longitude and height interpolate linearly in time. Input must span the whole scenario in strictly increasing order. Stops are repeated positions at distinct times. Speed uses local equirectangular distance with the WGS 84 equatorial radius at mean latitude. Climb uses height difference. The heading-change check divides the shortest change by the shorter adjacent segment duration and resets after a stop. It is a waypoint check. A physical turn trajectory, roads, navigation clearance, terrain, tides and weather are outside this model.
- Generate intermediate points from the first and last rows, duration, segment count, seed and spread. Zero spread produces direct interpolation. Positive spread applies independent uniform latitude and longitude offsets and allows up to 100 attempts. Check the full path against each local polygon. Use a single open list of latitude, longitude vertices per allowed area, exclusion and corridor. Close polygons implicitly. The corridor is itself an allowed area. Boundary touches fail. Reopen **Edit trajectory** to change the saved points and polygons.
- Default axes are geocentric nadir, along track and orbit normal for a spacecraft, or geodetic up, north and east for a terrestrial platform. Attitude rows use UTC, roll, pitch, yaw in degrees. Use two equal endpoint attitudes for a constant offset. Interpolate unwrapped angles. Rotate the first axis toward the second by yaw, the vertical toward the new first by pitch, then the vertical toward the new second by roll, with the paired axis rotated orthogonally at each step. Heading is independent of the route unless supplied. The mount tilt and bearing then act in this oriented frame.
- Visibility uses the closest point on the endpoint segment after scaling the ellipsoid to a unit sphere. Earth clearance is a scaled radial margin, rounded to zero within one micrometre at the surface. Self-observations are excluded. Fixed sites use their elevation mask. Directional masks interpolate linearly in azimuth across north, taking the higher of the two masks. Moving profiles without a horizon allow downward viewing. Earth obstruction still applies. For a pair without a site mask use Earth clearance and pointing. The legacy elevation-margin column is zero when no mask applies.
- Fixed sensors test a cone or rectangle. Tracking sensors require centered pointing within steering limits. The rate estimate uses the change in the local unit line of sight over a centered 0.1 s interval clipped to the study. Independent pair opportunity tests do not reserve the platform. Model 3 searches the union of sample, event and profile times, refines detected transitions by bisection, intersects exact availability intervals and requires continuous time for dwell and exposure. Short events can still be missed. Repeat with finer steps before relying on boundary results.

## Payload calculations

The registered model 3 observation uses the version 1 motion, optical and radio calculations. Scenario inputs, model versions, dependency versions, input digests, samples and windows travel with the JSON evidence. The original [Studio model and verification](STUDIO.md) describes the pinned orbit and Earth orientation conventions.

**Optics.** In detector mode, pixel pitch divided by focal length in the same units gives the small-angle sampling scale. Multiply by slant range in metres for normal-plane sample size and by detector counts for image width and height. Half angles are the arctangents of half the detector dimensions divided by focal length. These derived angles replace manual angles while the detector is enabled. Report uncompensated smear in pixels from apparent angular rate, exposure seconds and sampling scale. Use the optional minimum solar elevation for terrestrial targets with installed Earth orientation. The [pinhole GSD relation](https://support.pix4d.com/hc/en-us/articles/202557469) applies directly to a normal surface. Off-nadir results are local normal-plane estimates. Terrain-projected resolution, image interpretability and detection probability require further modeling. Solar direction uses [Astropy get_sun](https://docs.astropy.org/en/stable/api/astropy.coordinates.get_sun.html) with terrestrial rotation.

**Radio.** Supply frequency in MHz, transmitter power and threshold in dBm, gains in dBi, additional loss in dB and useful rate in Mbit/s. Compute free-space loss as 20 log10(4π × range in metres × frequency in Hz / light speed in m/s) using Astropy's light speed. Subtract this loss, optional interpolated off-axis attenuation and explicit losses from transmit power plus both gains. Subtract receiver threshold for link margin. The pattern clamps outside the table. Capacity in decimal MB is usable seconds times useful Mbit/s divided by eight. Assume a compatible receiver with the specified gain and no implicit interference or atmospheric loss. See [ITU-R P.525](https://www.itu.int/dms_pubrec/itu-r/rec/p/R-REC-P.525-4-201908-S%21%21PDF-E.pdf).

## Scheduling assumptions

Create one request per acquisition. Specify a sensor and target included in the analysis. A locked UTC start reserves an exact time if feasible. Manual mode checks only locked tasks. Automatic mode processes locked tasks first and then fills usable windows. Strategies rank by higher priority, earlier deadline, shorter duration, longer duration, smaller active energy or larger requested delivery volume. Deadline and request ID break ties. These deterministic heuristics make no optimality guarantee. Inspect the resulting timeline and rejection reasons. Select a task to move playback to its start.

One acquisition or transmission uses a platform at a time. Each radio receiver handles one transmission at a time. Slew between task directions is rest-to-rest. The transition uses angle divided by configured rate, or symmetric acceleration and braking with an optional cruise phase when acceleration is supplied. Settling is additional. The first task assumes readiness. Duty is the instrument's occupied fraction of the full analysis. Active load adds to idle load. A generation profile contains elapsed seconds and generation watts, held until the next row. Integrate net watts over elapsed hours, cap at battery capacity and check reserve. Track generated and transferred decimal MB over each interval. Capacity and initial usage are explicit for delivery. Energy and storage are ideal, without implicit losses.

Choose a separate radio on the collecting platform and a receiving target, set a UTC deadline and select one continuous contact or resumable transfer. Include both pairs in the analysis. Only acquired data can transfer. Completion exactly at the deadline counts. The schedule reports incomplete volumes and delivery status separately from acquisition. Interruption handling is bounded to 100 segments per request, with an additional overall transfer guard. A greedy search can miss a feasible arrangement.

## SDK and CLI

```sh
theatryx scenario examples
theatryx scenario examples delivery --output baseline.yaml
theatryx scenario examples delivery --variant --output trial.yaml
theatryx scenario run baseline.yaml --analysis opportunities
theatryx scenario plan baseline.yaml --analysis opportunities --goal priority
theatryx scenario variants baseline.yaml --spec sweep.json
theatryx scenario campaign baseline.yaml --analysis opportunities --spec sweep.json --preview
theatryx scenario campaign baseline.yaml --analysis opportunities --spec sweep.json
theatryx scenario route route.json
```

Example sweep.json

```json
{"seed":73,"count":5,"variables":[{"path":"facilities.coast.minimum_elevation_deg","low":5,"high":20}]}
```

Use low and high for uniform sampling. Add mean and sigma for bounded normal sampling, or replace bounds with choices for discrete values. Numeric UTC changes are offsets in seconds. For an existing fleet, analyses.opportunities.platform_count activates the first N selected observing platforms in selection order. Supply a pool as large as the desired maximum. Each sample is validated independently. The export includes seed, generator version, settings, draws, successful scenarios, errors and percentile summaries. Total covered time sums per-target union seconds. Campaigns allow at most 100 variants, 30 variables, 16 MiB estimated combined inputs and 6,000,000 estimated evaluations in total, including the baseline and any other designs in a study.

Example route.json

```json
{"seed":7,"segments":4,"spread_deg":0.002,"limits":{"kind":"aircraft","max_speed_mps":100},"start":{"time":"2025-01-01T00:00:00Z","latitude_deg":32,"longitude_deg":-62.2,"height_m":1000},"end":{"time":"2025-01-01T00:10:00Z","latitude_deg":32,"longitude_deg":-61.8,"height_m":1000}}
```

```python
from theatryx.studio import example, run_analysis, plan, campaign

study = example("delivery")
run = run_analysis(study, "opportunities")
schedule = plan(run, "priority")
print(schedule["deliveries"])
spec = {
    "seed": 73,
    "count": 5,
    "variables": [{"path": "facilities.coast.minimum_elevation_deg", "low": 5, "high": 20}],
}
print(campaign(study, "opportunities", spec)["summary"])
```

Additional SDK functions include `examples()`, `generate_route(spec)` and `generate(study, spec)`. The CLI goal names are priority, manual, deadline, count, coverage, energy and delivery. Run the installed parity exercise with `python -I tests/study_parity.py`. The development tests cover selected analytical cases and regressions. Independent engineering validation remains open.

## Study results

Use [Mission Results](MISSION.md) for previews, automatic comparisons, mission requirements, provider queries and exports. The randomized mission campaign revision 2 selects the station telescope observing Surveyor. The earlier camera case produced constant coverage across the example mask range.
