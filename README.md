# Theatryx

Build a local mission study, change an engineering assumption, and hand a reviewer the inputs and evidence behind the result. Theatryx includes a Python SDK, a command-line interface and a browser-based scenario editor in development.

| Choose | What you can run |
| --- | --- |
| [Core 0.0.1 on PyPI](https://pypi.org/project/theatryx/0.0.1/) | Sampled elevation study, YAML missions and explicitly registered local packages |
| [Core 0.0.2 candidate with Studio](#try-studio-from-source) | Offline authoring, design orbits, station masks, observation windows, comparisons and export |

**Mission Results development build.** [Run a decision study](docs/MISSION.md) with editable targets, inspect the evidence and export a reproducible snapshot. Try Browse examples → Ground network expansion → Run study. Use the optional reports extra alongside studio for Excel, Parquet, PDF and PNG.

**Unreleased engineering branch.** [Browse 19 editable studies](docs/STUDIES.md), configure moving platforms and payloads, schedule acquisitions, and run bounded local campaigns. Use a separate Studio library for model 3. This development build retains the candidate version label. Identify it by source revision and artifact hash.

## Reproduce a result

Use CPython 3.11–3.14 in an empty working directory. The examples were verified locally on Windows with Python 3.12.10.

```shell
python -m venv .venv
```

Activate with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in a POSIX shell.

```shell
python -m pip install theatryx==0.0.1
theatryx --version
theatryx init mission.yaml
theatryx validate mission.yaml
theatryx run mission.yaml
```

Look for **2 of 3 visible samples** in `steps.summary.output`. The synthetic station has a 10° elevation mask. At 00:00, 00:05 and 00:07 UTC the respective elevations are 0°, 45° and 90°. The unequal gaps give no continuous contact duration. [Study and assumptions](https://theatryx.io/study/) · [Verification cases](docs/VALIDATION.md)

To inspect the same study with Python, run this from the directory containing the mission.

```python
from theatryx import builtin_registry, load_mission, run

result = run(load_mission("mission.yaml"), builtin_registry())
assert result["steps"]["summary"]["output"]["visible_samples"] == 2
```

[Add a custom requirement package](docs/PACKAGE_SPEC.md#add-a-requirement-check) to consume this summary and test whether the station saw at least two samples. Packages run as trusted Python code. Review them before registration.

## Try Studio from source

Core 0.0.2 is **under review**. PyPI still offers 0.0.1. Use a fresh environment for Studio. If you have the candidate wheel, run the following from its directory.

```shell
python -m pip install "./theatryx-0.0.2-py3-none-any.whl[studio]"
python -m pip check
theatryx --version
theatryx studio --library review-library
```

Check for `theatryx 0.0.2`. The base wheel supports the CLI and SDK without the optional scientific dependencies. The bundled viewer works offline. Keep a copy of your previous library and recreate desktop launchers when changing environments. See the [candidate checks](docs/RELEASE.md).

Alternatively, use the source commands below from this checkout. For the short-pass study, follow the [replay instructions](docs/STUDIO.md#review-a-comparison-and-refine-an-observation) and compare your result with the [recorded model behavior](verification/studio-review.md).

```shell
python -m pip install ".[studio]"
theatryx studio
```

![Studio showing the coastal station, satellite and observation geometry on a globe](docs/coastal-globe.png)

*Historical coastal example. Globe rendered with CesiumJS and Natural Earth imagery.*

1. Choose **Open example** and **Run analysis**. Choose **Pin as baseline** and name it “Coastal 5 degrees”.
2. Select **Atlantic field station**. In **Properties**, set **Minimum elevation** to 20° and choose **Apply changes**. **Run analysis** still targets the coastal study.
3. Run again and open **Compare**. Surveyor loses about **624.45 seconds** of geometric coverage. Review the two affected pairs. Use **Save named run** to keep the trial and download the **Study bundle**.

Geometric visibility alone cannot establish acquisition or data delivery. Narrow windows can fall between checks. The example runs offline after installation. Catalog searches can contact external providers. The analysis limit is 200,000 estimated evaluations. Reduce the number of pairs or the time span before changing the search spacing. See [Studio guide](docs/STUDIO.md), [STK import support](docs/STUDIO_IMPORT.md) and [verification and known limits](verification/studio-review.md).

## Work with the project

[Contribute](CONTRIBUTING.md) · [Get help](SUPPORT.md) · [Report a security concern](SECURITY.md) · [Changes](CHANGELOG.md) · [Roadmap](docs/ROADMAP.md)

[Architecture](docs/ARCHITECTURE.md) · [Requirements](docs/REQUIREMENTS.md) · [Development checks](docs/RELEASE.md) · [Project vision](docs/VISION.md)

Core and its built-in packages use [Apache-2.0](LICENSE). See [third-party notices](THIRD_PARTY.md) for the viewer, data and dependencies.
