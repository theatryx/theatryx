# Engineering fidelity and verification · Core 0.0.5 development

Install the Studio extra from this checkout or its reviewed candidate wheel into a clean environment. Use a separate library. Older versions cannot open model 4. Keep the original scenario when upgrading.

```shell
python -m pip install ".[studio]"
theatryx studio --library review-library
```

In **Browse examples → Engineering fidelity**, choose **Image to analyst deadline** or a **Regional mission sizing** configuration. In the editor, **Engineering** exposes the spacecraft propagator, solar generation, optical projection and link tables. Selecting these options enables scenario and observation model 4 for the copy. Existing models 1–3 retain their meanings. Study formats 1 and 2 and the optional processing interface continue to work.

## Check a decision

Run the study and open **Mission Results → Verification → Verify results**. This separate, cancellable calculation halves sample spacing, event search spacing and boundary tolerance twice. With the default grids that means 60/20/0.1, 30/10/0.05 and 15/5/0.025 seconds. It reruns scheduling, resource checks, deliveries, enabled processing models, requirements and ranking. Each large Summary geometry job is split by sensor until it fits the engine limits. Coverage is reunited and all requests compete for resources in a single schedule per design.

Inspect the contact counts, delivery, resource extrema, margins and rank. Select **Data Explorer → Engineering convergence** or **Reference residuals** to filter and export rows. ZIP contains the original study and any attached verification report. Use **Save input snapshot** for exact replay. Saving a definition alone omits the computed evidence.

- **Provisional** indicates a completed run without attached verification.
- **Verified** means the tested outcomes were stable on these grids and any requested supported comparisons passed. Inspect the scope for exclusions. Finite grids may agree and still miss a contact.
- **Inconclusive** withholds a recommendation when event counts, completed deliveries, mandatory verdicts, feasibility or rank change. For up to eight changed pairs the report includes isolated probes at one second or finer and a half-step offset where workload limits allow. Check clipped endpoints when comparing shifted probes.
- **Discrepancy** indicates a failed numerical comparison. **Unsupported** identifies missing coverage, excessive refinement work or campaigns requiring individual trial replay.

Reports bind to a specific saved result, including original environment, timestamp, designs, versions and outcomes. A digest identifies data, without authenticating its author. Review imported evidence before relying on it. A new check replaces the attached report. Export earlier checks before doing so.

```shell
theatryx study --example image --out snapshot.json
theatryx verify snapshot.json --out convergence.json
theatryx study --example regional-both --detail summary --out regional.json
```

```python
from theatryx.studio import fidelity_study, run_study, verify_study

result = run_study(fidelity_study("image"))
report = verify_study(result)
assert report.applies_to(result)
print(report.status, report.recommendation, report.issues)
```

### Image to analyst deadline

A 60 s collection generates 60 MB. Compare a 50 mm and 100 mm lens with 5 µm pixels, both ground stations and a synthetic maximum central ground sample of 55 m. The 50 mm lens fails this constraint. Both 100 mm cases collect the image, but only the baseline site completes the transfer. Delivery finishes at 00:04:14.988600 UTC in the default study. This example has no implicit processing, daylight or detectability requirement.

To check analyst readiness, [build the optional processing example](EXTENSIONS.md) against this installation. Start Studio with `--enable-model theatryx-example-processing`. Add **Ground processing** and **Ready by deadline** to the study. The deadline is 00:10 UTC on 1 January 2025. The baseline 100 mm design has 45.0114 s remaining after 300 s of processing and misses by 134.9886 s with 480 s. An incomplete transfer has no readiness time. The delay model assumes no contention or queue.

### Regional mission sizing

Run the four one-day designs separately. Each has 24 spacecraft and 20 sites, with 48 acquisition requests of 60 MB, a 4 Wh reserve, 1 W idle consumption and 1 W full-sun production. Compare the results with the original model 3 study.

| SDK and CLI ID | Initial and maximum Wh | Storage MB | Original MB | Combined model MB |
| --- | ---: | ---: | ---: | ---: |
| regional-base | 15 | 100 | 1440 | 0 |
| regional-storage | 15 | 150 | 1440 | 0 |
| regional-power | 20 | 100 | 2400 | 1440 |
| regional-both | 20 | 150 | 2880 | 1440 |

For the largest design, independently enabling eclipse charging reproduces the shortfall. A 360 W acquisition uses 6 Wh in one minute. With full sunlight only balancing idle demand, eclipse losses leave insufficient energy for a second collection. Inspect rejected requests alongside the minimum charge of **accepted** tasks. The baseline grid misses a roughly 14.418 s opportunity from link_5_3 to site_3, so inspect the finer grids before choosing a configuration.

Use `fidelity_study("regional-both", stage)` with `legacy`, `orbit`, `imaging`, `charging`, `link` and `combined` to isolate assumptions. Run `python verification/decisions005.py OUTPUT combined orbit imaging charging link` to generate the five studies at each stage. Keep the separate schedules and design labels together.

## Physical model boundaries

- **Orbit.** Set `propagator: j2` on a GCRS design orbit containing **mean** elements. No conversion from osculating elements is implied. With WGS 84 radius and GM, J2 = 0.00108262668, p = a(1−e²), k = 3 J2 (R/p)² / 4, c = cos(i) and n = √(GM/a³), use corrected mean motion N = n[1 + k √(1−e²) (3c²−1)]. The node, periapsis and anomaly rates are −2kNc, kN(5c²−1) and N in rad/s. See the [secular equations](https://github.com/JuliaSpace/SatelliteToolboxPropagators.jl/blob/main/docs/src/man/propagators/j2.md) and [STK propagation scope](https://help.agi.com/stk/12.8.0/Content/stk/vehSat_orbitProp_2bodyJ2J4.htm). Short-period perturbations, drag, radiation pressure and third bodies are excluded. Retain SGP4 for TLEs.
- **Imaging.** Set `ground_projection` and optionally `max_ground_m` in optics. Intersect the central ray with the WGS 84 ellipsoid and differentiate the intersection in each detector direction for a square pixel. Fixed sensors use the mounted axis and roll. Tracking centers the ray on the target. The two detector spans are chords between opposing edge intersections. Check the corresponding validity flags before using values. Missing intersections have zero placeholders and an invalid central ray fails the opportunity. Ground spacing describes geometric sampling, without terrain, distortion or image quality guarantees.
- **Lighting.** Set `eclipse` on spacecraft power without a generation profile. Installed IERS B data and Astropy solar vectors determine the apparent solar disc. Approximate occultation by angular disc overlap using the ellipsoid limb in the Sun–Earth plane. Refine transitions to 0.01 s and integrate each partial-light interval with 16 midpoint segments. Solar fraction 0 means umbra, 1 means direct sunlight. Multiply full-sun watts by solar fraction. Limits include ideal charge storage, fixed full-sun power and no panel attitude, ageing or lunar eclipse. Target elevation above the local horizon is a separate optical constraint.
- **RF.** The [existing free-space budget](STUDIES.md#payload-calculations) supplies link margin. An optional `rate_table` contains increasing minimum dB and positive useful Mbit/s pairs starting at 0 dB. Use the highest reached threshold. Negative margin disables transmission. The examples use [0,1], [28,2.5] and [34,5] with a 5 Mbit/s ceiling. These are illustrative operating points. Refine detected crossings and sum rate × duration / 8 for decimal MB. Continuous transfers require sufficient uninterrupted capacity. Resumable transfers retain partial volume. The scheduler is heuristic.

## Optional local STK comparison

Ordinary Core and Studio runs require no STK installation. On a licensed Windows host install the Python API wheel supplied with STK Desktop 12.8 in the same environment. The documented adapter uses a new hidden session, only explicit numeric parameters and temporary data. It closes its own session at exit.

```powershell
python -m pip install "C:\Program Files\AGI\STK 12\bin\AgPythonAPI\agi.stk12-12.8.0-py3-none-any.whl"
theatryx verify snapshot.json --stk --out comparison.json
```

Include the same explicit `--enable-model` flags for studies using trusted processing. Import the result in Verification. Inspect the coverage text. The command covers up to four distinct design orbits, lighting and supported nadir cone or steering-envelope access to stationary sites among the first twenty pairs per design. It excludes custom orientation, nonconical and oriented mounts, and moving targets. The release scripts exercise additional cases independently.

[Reference methods, measured comparisons and remaining gaps](../verification/fidelity.md). All claims concern synthetic test inputs. Physical validation against measured observations remains open.
