# Theatryx

**0.0.8 development · Engineering design and solution exploration.** [Build equipment, diagnose a failed requirement and test a change](docs/EXPLORATION.md). Review every experiment before running it.

**0.0.7 candidate · Engineering correctness and usability.** [Review the new workflow and evidence format](docs/ENGINEERING.md). From a reviewed checkout, install with `python -m pip install ".[studio,reports]"` and start `theatryx studio`. Choose an engineering question or use **New scenario**. In **Browse examples**, choose a study and select **Inspect architecture** to see its platforms, sensors and engineering settings. Pin a baseline, investigate a failed requirement and test one change in a working copy. Save equipment locally or explicitly publish a revision to a shared folder. The published instructions below remain pinned to 0.0.6.

**Core 0.0.6 · Advanced trade studies** — [Explore alternatives](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/TRADES.md) with design grids, shared uncertainty draws, per-trial models, Pareto comparisons and numerical verification. Install Studio with `python -m pip install "theatryx[studio]==0.0.6"`. Launch `theatryx studio` and choose **Trade studies → Ground network sizing**. Back up your library before upgrading.

## Published installation and examples

**Core 0.0.6 · Engineering fidelity and validation** — [Check the assumptions behind a mission decision](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/FIDELITY.md). Compare image payloads, four regional architectures and optional STK 12 reference data.

Build a local mission study, change an engineering assumption, and hand a reviewer the inputs and evidence behind the result. Theatryx includes a Python SDK, a command-line interface and Studio, a local browser-based scenario editor.

| Choose | What you can run |
| --- | --- |
| [Core 0.0.6](https://pypi.org/project/theatryx/0.0.6/) | Sampled elevation study, YAML missions and explicitly registered local packages |
| [Core 0.0.6 with Studio](https://github.com/theatryx/theatryx/blob/v0.0.6/README.md#install-studio) | Offline authoring, design orbits, station masks, observation windows, comparisons and export |

**Trusted Studio models.** [Build a local ground-processing model](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/EXTENSIONS.md) and compare product readiness after a downlink. The standalone example is optional. Only enable packages you trust to run with your permissions.

**Mission Results.** [Run a decision study](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/MISSION.md) with editable targets, inspect the evidence and export a reproducible snapshot. Try Browse examples → Ground network expansion → Run study. Use the optional reports extra alongside studio for Excel, Parquet, PDF and PNG.

**Example library.** [Browse 22 editable studies](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/STUDIES.md), configure moving platforms and payloads, schedule acquisitions, and run bounded local campaigns. Explore the additional model 4 designs in **Browse examples → Engineering fidelity**. Keep a backup before upgrading a saved study.

**Larger studies.** Choose Full to inspect samples or Summary to retain windows, schedules and resource history without the sample tables. Try [Regional Network Optimization](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/STUDIES.md#one-day-studies). The included cases are synthetic. Runtime and memory depend on the scenario and machine.

In **Mission Results → Verification**, refine the search and compare verdicts. A changed event count or ranking withholds the recommendation. Numerical agreement on these synthetic inputs cannot establish flight accuracy.

## Reproduce a result

Use CPython 3.11–3.14 in an empty working directory. The examples were verified locally on Windows with Python 3.12.3.

```shell
python -m venv .venv
```

Activate with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in a POSIX shell.

```shell
python -m pip install theatryx==0.0.6
theatryx --version
theatryx init mission.yaml
theatryx validate mission.yaml
theatryx run mission.yaml
```

Look for **2 of 3 visible samples** in `steps.summary.output`. The synthetic station has a 10° elevation mask. At 00:00, 00:05 and 00:07 UTC the respective elevations are 0°, 45° and 90°. The unequal gaps give no continuous contact duration. [Study and assumptions](https://theatryx.io/study/) · [Verification cases](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/VALIDATION.md)

To inspect the same study with Python, run this from the directory containing the mission.

```python
from theatryx import builtin_registry, load_mission, run

result = run(load_mission("mission.yaml"), builtin_registry())
assert result["steps"]["summary"]["output"]["visible_samples"] == 2
```

[Add a custom requirement package](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/PACKAGE_SPEC.md#add-a-requirement-check) to consume this summary and test whether the station saw at least two samples. Packages run as trusted Python code. Review them before registration.

## Install Studio

Install Studio in a fresh environment. For Excel, Parquet, PDF and PNG exports, replace `[studio]` with `[studio,reports]`.

```shell
python -m pip install "theatryx[studio]==0.0.6"
python -m pip check
theatryx --version
theatryx studio --library study-library
```

Check for `theatryx 0.0.6`. The base wheel supports the CLI and SDK without the optional scientific dependencies. The bundled viewer works offline. Keep a copy of your previous library and recreate desktop launchers when changing environments. See the [release checks](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/RELEASE.md).

## Try Studio from source

Alternatively, use the source commands below from this checkout. For the short-pass study, follow the [replay instructions](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/STUDIO.md#review-a-comparison-and-refine-an-observation) and compare your result with the [recorded model behavior](https://github.com/theatryx/theatryx/blob/v0.0.6/verification/studio-review.md).

```shell
python -m pip install ".[studio]"
theatryx studio
```

![Studio showing the coastal station, satellite and observation geometry on a globe](https://raw.githubusercontent.com/theatryx/theatryx/v0.0.6/docs/coastal-globe.png)

*Historical coastal example. Globe rendered with CesiumJS and Natural Earth imagery.*

1. Choose **Open example** and **Run analysis**. Choose **Pin as baseline** and name it “Coastal 5 degrees”.
2. Select **Atlantic field station**. In **Properties**, set **Minimum elevation** to 20° and choose **Apply changes**. **Run analysis** still targets the coastal study.
3. Run again and open **Compare**. Surveyor loses about **624.45 seconds** of geometric coverage. Review the two affected pairs. Use **Save named run** to keep the trial and download the **Study bundle**.

Geometric visibility alone cannot establish acquisition or data delivery. Narrow windows can fall between checks. The example runs offline after installation. Catalog searches can contact external providers. The analysis limit is 200,000 estimated evaluations. Reduce the number of pairs or the time span before changing the search spacing. See [Studio guide](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/STUDIO.md), [STK import support](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/STUDIO_IMPORT.md) and [verification and known limits](https://github.com/theatryx/theatryx/blob/v0.0.6/verification/studio-review.md).

## Work with the project

[Contribute](https://github.com/theatryx/theatryx/blob/v0.0.6/CONTRIBUTING.md) · [Get help](https://github.com/theatryx/theatryx/blob/v0.0.6/SUPPORT.md) · [Report a security concern](https://github.com/theatryx/theatryx/blob/v0.0.6/SECURITY.md) · [Changes](https://github.com/theatryx/theatryx/blob/v0.0.6/CHANGELOG.md) · [Roadmap](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/ROADMAP.md)

[Architecture](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/ARCHITECTURE.md) · [Requirements](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/REQUIREMENTS.md) · [Development checks](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/RELEASE.md) · [Project vision](https://github.com/theatryx/theatryx/blob/v0.0.6/docs/VISION.md)

Core and its built-in packages use [Apache-2.0](https://github.com/theatryx/theatryx/blob/v0.0.6/LICENSE). See [third-party notices](https://github.com/theatryx/theatryx/blob/v0.0.6/THIRD_PARTY.md) for the viewer, data and dependencies.
