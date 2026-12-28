# Working with an STK study

This is an unreleased Studio development feature. From **Scenario library**, choose **Import STK**. From an open study, use **File → Import STK** to merge. Choose one unprotected VDF, a ZIP of a scenario folder, the folder itself, or loose object files. Include the scenario and parent files when available. Review the names, units, model limitations and missing references. A group name lets you keep a second copy when stable source identifiers collide.

**Review native replacements before applying** opens an editable preview. You can also keep a partial study and return to **Imported objects** later. Defining a replacement design orbit or sensor records that decision in the source inventory. A selected unresolved object blocks the affected analysis. Other complete analyses can run. A new study made from loose objects needs explicit UTC bounds. A merge uses the open scenario’s time bounds. Save commits the complete document to the local library with its normal revision check.

| Input | Native result in this build | Conditions to review |
| --- | --- | --- |
| Scenario `.sc` | UTC analysis interval and object hierarchy | UTC Gregorian dates, one scenario per import. External environment settings require a separate choice. |
| Facility `.f`, place `.plc`, target `.t` | Distinct ground roles sharing WGS 84 point geometry | Earth, ellipsoidal height in metres and terrain disabled. Geodetic latitude/longitude in degrees. The preview identifies a source elevation mask or the adopted local horizon. |
| Satellite `.sa` | Earth-centered ICRF two-body elements, a single readable TLE, or supported saved Cartesian ephemeris | A different force model, attitude, frame, interpolation or missing reference requires review. The importer retains the object and recognized source fields. |
| Ephemeris `.e` | Earth ICRF Cartesian position and velocity, epoch seconds, first-order Lagrange interpolation | Explicit Earth, ICRF and UTC epoch required. Metres or kilometres convert to SI. Discontinuous segments, other interpolation orders and extrapolation are unsupported. A relative reference may bind a supplied ephemeris to a satellite. |
| Sensor `.sn` | A supported simple cone or square rectangle with fixed quaternion and a resolved parent | Ground source axes are north/west/up. The recognized satellite frame is unoffset ECI VVLH. An asymmetric STK rectangle needs an explicit width-axis choice. Targeted pointing retains the source target for review before using ideal geometric tracking. Schedules, light-time corrections and custom attitudes require separate models. |
| Other referenced objects | Named inventory entries | External resources, terrain, graphics, scripts, embedded executables and custom components do not participate in calculations. |

The standalone reader operates on supplied bytes. It reads the manifest and length-delimited members of the recognized gzip VDF layout in memory. It never opens a referenced path on the host or installs a vendor binary. Bounds are 64 MiB of uploaded input, 256 MiB expanded and 4,096 files. Native scenario documents are limited to 4 MiB. Keep original source files separately. The native inventory retains supported properties, source names, parent and target links, diagnostics and object digests.

### CLI and SDK

For a satellite with saved Earth ICRF positions and velocities, the optional linear-interpolation checkbox (CLI `--linear-ephemeris`) explicitly replaces supported OnePt, Hermite or higher-order Lagrange interpolation. The preview records the source method and the choice. Use the time spacing and independent reference data to assess any between-sample error.

```shell
theatryx scenario import-stk study.vdf
theatryx scenario import-stk study.vdf --output imported.yaml
theatryx scenario import-stk site.f camera.sn --into baseline.yaml --output merged.yaml
theatryx scenario import-stk site.f --start 2025-01-01T00:00:00Z --end 2025-01-01T03:00:00Z --output site.yaml
```

```python
from pathlib import Path
from theatryx.studio import apply_stk, preview_stk

preview = preview_stk({"study.vdf": Path("study.vdf").read_bytes()})
scenario = apply_stk(preview)
```

The STK 11.1 Orbit_Transfers VDF matched the scenario files extracted by STK Desktop. A coastal facility and sensor saved separately as an STK 12.8 VDF and native scenario folder also matched. Both comparisons covered the interval, object inventory, relationships, translated fields and diagnostics. A genuine STK 13 comparison remains open. Check another pair with `python verification/stk_pair.py study.vdf extracted-folder`. [Verification record](../verification/studio-import.md)

The format and sensor mappings use these vendor references. [Ansys VDF authoring](https://help.agi.com/stk/Content/stk/author.htm) · [Ansys scenario extraction](https://help.agi.com/stk/content/stk/extract_VDF.htm) · [Ephemeris file conventions](https://help.agi.com/stk/content/stk/importfiles-02.htm) · [Sensor reference axes](https://help.agi.com/stk/Content/stk/referenceFramesSensorPointing.htm) · [Rectangular sensor axes](https://help.agi.com/stk/Content/stk/sn-01.htm)
