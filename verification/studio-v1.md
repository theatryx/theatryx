# Studio v1 development review

This historical review covers the first Studio build of version 0.0.2.dev0, including the scenario SDK, browser editor, offline assets and local library. The reviewed implementation closes SQLite handles explicitly and checks the installed lifecycle on Windows. [Studio guide and model assumptions](../docs/STUDIO.md)

## Local verification

| Check | Observed result |
| --- | --- |
| Windows x64, CPython 3.12.10 | 72 tests passed. Ruff lint, formatting and strict mypy passed. |
| Distribution | Isolated offline build produced the sdist and built the wheel from it. Both passed strict Twine checks. |
| Clean Core installations | Separate wheel and sdist installs from the local wheelhouse passed CLI smoke checks and reproduced two of three visible samples. The two JSON files had identical bytes. |
| Clean Studio installation | Installed the final wheel with its Studio extra from local wheels. The interpreter imported its own installed package and pip reported consistent dependencies. |
| Installed browser workflow | Edge 159 on Windows created a blank study, placed a facility, added a design satellite, attached fixed and tracking sensors, saved and reopened a multi-pair analysis, imported and exported YAML, and reproduced the browser result through the CLI. The test exercised invalid edits, parent renaming and deletion, Save As, stale results, map/globe switching and window selection. External browser requests were blocked and none were attempted. |
| Independent references | Regenerated all four fixtures with Orekit 13.1.9 and checked their data against the committed JSON. Maximum position-vector residual was 0.0128 m across the tested instants. Maximum observed window-boundary difference was 0.0340 s across the tested cases. |
| Concurrent saving | Competing updates to the same revision produced one committed save and one conflict. |

The wheel SHA-256 is `40bbb9537403a8f14e64e7e23e49778bbc2f1f0d05bb591b14e006a5c2e2ebbc`. The source archive SHA-256 is `38f9b1faa8897ba36d4f0c92d3faf9610cf3d5546ce261f28428068ecb09e214`. The Core reference result from both installations had SHA-256 `32d6881de8feac9b17c0ed015198935026a07ea3e61a67c7b91faab3ec812a93`.

## Companion website

The companion website documents the initial Studio features. It includes a globe screenshot and downloadable coastal scenario and result. The installed CLI and SDK produced the same coastal result. The original v0.0.1 sampled study remains a separately identified historical case. [Studio evidence](https://theatryx.io/studio/)

The website passed `npm run build` and generated six pages. Local Chromium-family browser checks exercised all six at 1440 px and 390 px, verified the Studio commands and screenshot, checked 32 local links and assets, exercised the reference sample selector and tested the edited pilot inquiry. Both review branches are local.

## Applicability and remaining verification

Observation times apply to ideal point geometry, two-body motion and the specified pointing assumptions. Short windows or gaps between event checks can be missed. The pinned final Earth-orientation series limits supported scenario dates. Numerical verification covers the documented fixtures. Physical sensor validation, independent user studies, and the hosted cross-platform CI matrix remain outstanding. Merge and publication require owner review.
