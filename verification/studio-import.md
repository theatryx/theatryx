# Studio v1 development verification

## STK data

The standalone importer was exercised on two installed Ansys training VDFs, a training scenario folder and a coastal case created in STK Desktop. Vendor software and training files were used locally for verification.

| Input | Record | Observed result |
| --- | --- | --- |
| Orbit_Transfers.vdf | STK 11.1.0, SHA-256 `727694feb689f6ae7264b8e468bf6fca8c76816ec99c3b9fd6b732a6198501d9` | Matched the three-record scenario folder extracted by STK 12 Desktop. Both Astrogator satellites remained available for review. |
| Models_And_Movies.vdf | STK 12.1.0, SHA-256 `dd026cc0d945a11bd63967b5722a7c0f2ef4f02c07fb7fdc77c0cfed38d91084` | Twelve inventory records. The Atlanta facility translated with its five-degree minimum elevation. |
| CoastalArchiveReview.vdf | STK 12.8, SHA-256 `81555be5bda6215627f6758246a6315d468a4df3e581d258ac931aba61be9fc7` | Created the Beach facility and its Camera sensor in STK Desktop. The authored VDF matched the separately saved native scenario folder. |
| Heliograph training folder | STK 11.0.0 | Two facilities translated. Default import retains the J2/J4 satellites for review. Explicitly choosing linear interpolation imported 1,297 GEO and 12,961 LEO saved states. The resulting native JSON was 1,648,010 ASCII characters on this checkout. |

The installed SDK returned equivalent previews for both independent VDF/folder pairs using `verification/stk_pair.py`. The comparison covers the study name and interval, object inventory and relationships, translated fields and diagnostics. It excludes per-file digests and the writer stamp, which can change when STK serializes an object. The automated corpus also checks loose files, ZIP and a synthetic VDF, native round trips, parent links, compatible and unsupported frames, invalid data, collision isolation and analysis-specific blocking. The SDK and CLI operate on the same preview.

## Computation

- Vallado’s published TEME epoch vector for satellite 00005, converted independently with Astropy’s coordinate API, is the ITRS reference. The regression tolerance is 0.02 m for this single epoch. It does not characterize physical TLE accuracy. [Vallado verification](https://celestrak.org/publications/AIAA/2006-6753/)
- Analytic cases check a 90-degree rectangular roll with a 15-degree offset ray, an observer at two equatorial radii with a fully visible WGS 84 limb, an empty space-facing footprint, and a linear inertial state midpoint. Other checks cover clipping, overlapping and touching passes, the absence of evaluated pairs, comparison over a shared interval, stale drafts, exact run export and use of predicted EOP.
- The existing four Orekit reference cases still apply to the synthetic two-body model. Independent physical validation of sensor pointing accuracy, tracking performance, and interpolation error for an operational spacecraft remains outstanding. [Earlier evidence](studio-v1.md)

## Official release gates

The historical import build passed 83 pytest cases, Ruff lint and format checks, and strict mypy on Windows. The isolated build produced a wheel from the source distribution. Both archives passed strict Twine checks and clean offline Core installation tests. A fresh installation of the wheel with the Studio extra passed pip dependency checks and the offline Edge acceptance workflow, including native file interchange, undo, named-run bundle download and STK object resolution.

The installed coastal CLI result matched the SDK result, including mission SHA-256 `d0ae11b71433215141798d9b00c2b1272d0401bc97e457e2bc9c93030c1724c0`. The historical version 1 coastal input still reproduced its original mission hash and both pair outputs. The companion website development branch refreshed the two coastal downloads, globe screenshot, Studio guide, comparison and roadmap for this revision. The website build completed all six pages. Local Edge checks covered all three affected pages at 1440 and 390 pixels, local links and the two evidence downloads. [Studio evidence](https://theatryx.io/studio/)

STK 13 compatibility still needs a representative vendor-authored unprotected VDF and its matching native scenario folder. The vendor’s volcano-observation starter VDF requires an authenticated download. [Ansys starter scenario](https://help.agi.com/stk/Content/training/SMAD_SatOrbitDesign.htm)

The original workflow targeted installed browser tests on Windows, macOS and Linux. See the [release guide](../docs/RELEASE.md) for current CI coverage. At the time of this review, a remote CI run, native launcher acceptance on macOS and Linux, external engineer acceptance, and owner release approval remain open.

The generated Windows command launcher started the installed interpreter and served the format 2 example on its own loopback URL. The local browser and API health checks used the installed files. The companion website records the two vendor comparisons and the outstanding release checks. Its six-page build, links on the three affected pages and both evidence downloads passed after this update. [Studio evidence](https://theatryx.io/studio/)
