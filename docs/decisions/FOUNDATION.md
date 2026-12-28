# Foundation decisions

The initial checkout contained a README and Python ignore rules. There were no implementation or compatibility obligations beyond preserving that history. The implementation sequence was to establish the mission and package contracts, run one composed study, verify its geometry against independent references, then build and install both distributions.

| Decision | Rationale and alternatives | Revisit when |
| --- | --- | --- |
| Python src-layout, setuptools, Pydantic 2 and PyYAML | Standard wheels and sdists serve both SDK and CLI. Pydantic supplies strict checks and JSON Schema from one declaration. Python dataclasses alone would need a second validation/schema implementation. PyYAML is the only direct runtime library added for file interchange. | An author cannot express a necessary scientific contract |
| Versioned YAML with a bounded data-only subset | Human-editable scenarios can be committed to Git. JSON-compatible scalars, explicit keys and model versions make inputs inspectable. JSON-only authoring sacrifices comments. | Larger datasets need separately hashed resources |
| Explicit registration with one typed output per capability | Ordinary Python packaging handles installation. Users share contract types and bind ports by name. Entry points would aid discovery but importing installed code implicitly expands the trust boundary. | Independently distributed models demonstrate a need for metadata-only discovery or multiple versions |
| Deterministic, single-process graph | Python graphlib handles ordering and cycles. Sorted ready groups stabilize independent steps. A database, graph framework or distributed scheduler adds no benefit to this study. | Measured workloads or feedback loops exceed this execution model |
| WGS 84 supplied-position geometry and count metric | Standard ellipsoidal geometry has public analytical references. Exact cardinal cases and an off-axis published case can catch sign, axis, latitude and height mistakes. A propagation engine would add time, frame, dataset and verification requirements before the package boundary could be tested. | A trajectory adapter meets its own benchmark and offline-data criteria |

## Scientific library selection

The first calculation requires one geodetic origin and one small linear transformation per supplied position. Scalar standard-library math has no extra installation cost. None of the following candidates is a runtime dependency. The assessment covers documented capabilities and expected integration costs. Throughput, wheel coverage across the full matrix and engineering accuracy for a future adapter still require measurements against the intended use case.

| Candidate | Scientific fit and integration assessment |
| --- | --- |
| Orekit | Broad flight dynamics, frame and time models, with a Java/Maven ecosystem and auxiliary data. Strong candidate for an independent reference or a larger adapter. A JVM and data configuration add deployment and maintenance work for a Python CLI. Apache-2.0. [Project source and documentation](https://github.com/CS-SI/Orekit) |
| Brahe | Rust/Python astrodynamics interfaces. Native code could help batch propagation. Check wheels, offline Earth orientation data, numerical references and update policy for the chosen release. MIT. [Project](https://github.com/duncaneddy/brahe) |
| sgp4 | Direct fit for an element-set adapter. Published lineage and verification examples support numerical comparison. Its TEME output needs an independently verified conversion before binding to an Earth-fixed input. Compiled acceleration and a Python fallback merit separate performance checks. MIT. [Package documentation](https://pypi.org/project/sgp4/) |
| Skyfield | Python interface for times, satellite positions and observer geometry. Useful comparison implementation. Record its underlying SGP4 dependence when claiming independence and pre-provision needed data for offline runs. MIT. [Documentation](https://rhodesmill.org/skyfield/) · [Package](https://pypi.org/project/skyfield/) |
| GeographicLib | C++ provides geocentric and local Cartesian conversions, useful independent benchmark candidates. Language bindings cover different subsets. Confirm the exact API before adding a native dependency. MIT. [Library overview](https://geographiclib.sourceforge.io/) |
| Astropy | Time and coordinate framework with a broader scientific dependency stack. Evaluate frame conventions, IERS table provenance and offline behavior for a future adapter. BSD-3-Clause. [Project](https://www.astropy.org/) · [Distribution](https://pypi.org/project/astropy/) |
| OpenMDAO | Component composition and derivative-based multidisciplinary optimization suit a future trade-study adapter. Its solver and numerical stack add unnecessary installation and execution complexity for two sequential scalar packages. Apache-2.0. [Project](https://github.com/OpenMDAO/OpenMDAO) · [Distribution](https://pypi.org/project/openmdao/) |

Before adoption, review the candidate release history, maintained documentation, API stability, transitive and dataset licenses, wheels on supported platforms and offline install size. Benchmark the same workloads and compare against independently sourced cases with stated tolerances. Documentation alone cannot establish either throughput or physical validity.

NumPy and SciPy could serve a measured vector-processing need. NetworkX, Astropy, Arrow, Parquet and DuckDB have no required role in the initial two steps. A future Studio would consume Core outputs through an adapter and keep visualization dependencies outside the headless install. A lunar water-recovery model can use other contracts, units and sources with the same registry and compiler.
