# Reproducing the engineering comparisons

Use an isolated local Windows installation with the Studio extra and licensed STK 12.8 Python API. Create an empty build/rc005 directory for evidence. Run the following from the source root. The test cases generate their own synthetic objects. Keep proprietary files out of the distribution.

```shell
python verification/stk_orbits.py
python verification/stk_geometry.py
python verification/stk_payloads.py
python verification/processing005.py build/rc005/readiness
```

Core uses UTC epochs, SI states and the installed IERS B table. Generate a temporary CSSI EOP file from those same data for the separate STK scenario. Pin distance and time units, ICRF initial conditions, ellipsoidal station locations, no terrain, no light time and 0.001 s STK event convergence. Use the [STK classical state interface](https://help.agi.com/stk/Subsystems/connectCmds/Content/cmd_SetStateClassical.htm) and [access configuration](https://help.agi.com/stk/12.8.0/SubSystems/connectCmds/Content/cmd_AccessConfig.htm). The first local comparison used outdated STK orientation data and differed by over 26 m. Do not compare Earth-fixed positions using unmatched rotations.

| Representative check | Maximum observed difference | Target |
| --- | ---: | ---: |
| Circular and eccentric two-body, one day at 60 s | 0.254 m, 0.000283 m/s | 1 m, 0.001 m/s |
| Inclined and near-polar secular J2, one day | 0.842 m | 100 m |
| Vallado 00005 SGP4, one day | 3.363 m | 10 m |
| Common-state station range, azimuth and elevation | 0.000004 m, under 0.000001° | 1 m, 0.001° |
| Ground-track nadir direction | 0.000002° | 0.001° |
| Daylight and umbra edges | 0.114 s | 1 s |
| Image study geometric access | 0.038 s | 0.1 s |
| First regional radio geometry | 0.033 s | 0.1 s |
| Free-space received power and threshold margin | under 0.000001 dB | 0.05 dB |

Reported maxima are rounded up. The communications check uses STK isotropic received power plus the declared receiver gain, loss and threshold. The moving-platform checks compare shared geodetic route samples for aircraft, ship and ground vehicle, with no claim about turn dynamics. Linked and occulted spacecraft check event counts and durations. The common-state geometry check reuses STK states to isolate the viewing calculation. These checks do not establish measured accuracy for arbitrary scenarios.

The 22 historical studies remain a separate SDK regression suite. Use the following coverage map when reviewing changes.

| Cases | Primary evidence |
| --- | --- |
| First observation, Camera field of view, A missed short pass, Elevation mask, Ground network expansion, Constellation revisit | Orekit circular and eccentric fixtures, mask and short-event regressions, STK station geometry |
| Agile imaging, Optical payload selection, Directional obstruction | Steering, dwell, horizon interpolation and independent off-axis equatorial imaging tests |
| Airborne survey, Maritime observation, Mobile ground tracker, Vehicle contact, Spacecraft crosslink | Route fixtures, analytical relative geometry and STK route samples and crosslink checks |
| Competing requests, Power-constrained mission, Storage-constrained mission, Downlink station selection | Independent activity ledgers, scheduling constraints, link model, transfer and processing checks |
| Randomized mission campaign, Mission Robustness Campaign | Exact trial inputs, seeded outputs, rejection reasons and individual replay |
| Constellation Coverage Study, Regional Network Optimization | Walker layout, contact unions, a representative STK regional link, four scheduling designs and refinement checks |

Analytic tests check off-axis sample spacing within 0.5%, energy within 0.01 Wh and data within 0.01 MB. Compare delivery against reference time within 0.1 s for matched contacts and rate intervals. Require exact verdicts, contact counts and discrete choices outside documented sensitivity cases. Where STK does not represent equivalent assumptions, report the gap. Full rectangular pointing, arbitrary attitude profiles, mobile-to-mobile access and imported ephemeris interpolation do not yet have comprehensive direct STK parity.
