# Requirements and acceptance

Studio v1 adds local scenario authoring, offline 2D and 3D playback, facility and satellite sensors, and multi-pair observation studies. Acceptance includes an installed-browser workflow from blank scenario to exported windows, CLI/SDK agreement, conflict-safe saves, and independent geometry and event fixtures. [Studio verification](STUDIO.md#dependencies-and-verification)

| ID | v0.0.1 requirement | Acceptance evidence |
| --- | --- | --- |
| F01 | Install importable Core and CLI from a wheel built from the source archive | Build, clean environment, version and CLI smoke run |
| F02 | Parse versioned YAML and reject incomplete, ambiguous or incompatible inputs | Loader and compilation tests, including malformed bindings and schema fields |
| F03 | Discover and explicitly register trusted capabilities | Registry description and an independently defined package executed by the SDK |
| F04 | Resolve exact selections and order dependencies deterministically | Forward references, missing packages, cycles and independent steps exercised |
| F05 | Compute WGS 84 sampled elevation against an explicit mask | Analytical axis cases and an off-axis published topocentric benchmark |
| F06 | Compose a second capability | Count visible samples in an irregularly sampled synthetic mission |
| F07 | Export JSON with inputs or hashes, software, contracts and evidence | Serialization, provenance and repeat-run checks |
| F08 | Run offline after installation | Packaged mission initialized and executed outside the checkout |
| F09 | Prepare reviewable distribution artifacts and document release controls | Inspect wheel, sdist, CI workflow, owner configuration and local release report |

The initial acceptance boundary ends at local artifact review. Only claim coverage for platforms actually tested. Licensing, making the repository public and publishing require separate decisions.

For a future public alpha, require a verified trajectory adapter, independently checked event times, one reproducible trade study, permissioned MCP execution, a local workbench and an external engineer reproducing both a study and an extension. Longer-term objectives include multi-domain workflows and cross-engine comparisons. Cloud, billing, a marketplace, distributed execution and general synchronized co-simulation are outside this release.
