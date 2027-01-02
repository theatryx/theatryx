# Verify Core 0.0.6

Run the [development checks](../CONTRIBUTING.md) in an isolated environment. Use an empty output directory for each candidate. From the checkout run

```shell
python -m build
python -m twine check --strict dist/*
python tests/smoke_dist.py dist/theatryx-0.0.6-py3-none-any.whl
python tests/smoke_dist.py dist/theatryx-0.0.6.tar.gz
```

The build produces a source distribution and builds the wheel from it. Inspect both inventories and third-party notices. Each smoke test installs outside the checkout, exercises the CLI and reproduces the sampled verdict. For an offline test supply `--wheelhouse PATH`. Install the Studio extra from the wheel in another clean environment and run `python tests/studio_browser.py --python PATH_TO_INSTALLED_PYTHON` with Playwright and Chromium available to the test harness.

## Desktop acceptance

Run the installed wheel in five fresh processes per workload. Use a new output path. Record hardware, package identity, all errors, time ranges and peak engine memory. The harness includes final JSON serialization in elapsed time. Each trial must complete within 2 GiB peak resident memory. Median budgets are 30 s for walker35, 120 s for each regional case and 600 s for robustness25. Stress is exploratory. Compare the coastal case and scientific references separately.

```shell
python -I verification/scale_suite.py measurements.jsonl coastal walker35 regional regional480 regional-both robustness25 stress
```

## Workspace acceptance

Use a disposable library. At 1366×768 and 1920×1080 open View and toggle Explorer and Properties independently, resize a pane with arrow keys and reopen the same library to confirm the saved preference. Try the [baseline exercise](STUDIO.md#iterate-on-a-study) and confirm the station change affects both pairs. Verify the workload limit before running an oversized case, the warning on the short-pass case and the saved bundle on replay. Keep the previous archives separate even when the version string is identical.

## Acceptance checklist

Use the same wheel and source archive for every review. Build from a clean checkout with LF text files. Record SHA-256 for both distributions and compare the installed Python files to the checkout. Keep the version, source revision, source fingerprint and archive digest together.

1. For CPython 3.11 through 3.14 on Windows, macOS and Linux, record the system and Python version. Run both smoke tests. Install the Studio wheel in a new environment with `python -m pip install "./dist/theatryx-0.0.6-py3-none-any.whl[studio]"`. Run `python -m pip check`. Confirm `theatryx --version` and that `theatryx.__file__` points inside that environment before running the tests against it.
2. In a separate environment initialize a mission with 0.0.1. Upgrade using the local wheel, validate and rerun the original mission. Expect two visible samples of three. Then add the Studio extra. Keep original libraries and previously exported bundles intact.
3. On each native desktop use a disposable account with a fresh home directory. Run `theatryx studio --create-launcher DIRECTORY` in the installed environment, using an empty existing directory. Open the generated launcher from the desktop. Confirm the browser connects to loopback, create and save the coastal example, exit with **File → Stop Studio**, relaunch, reopen, rerun offline and stop again. Test both the launcher and the installed [browser workflow](STUDIO.md#dependencies-and-verification). Report failures and unavailable machines separately.
4. Follow the [comparison and short-pass exercise](STUDIO.md#review-a-comparison-and-refine-an-observation). Compare CLI and SDK outputs, verify the sample and event warnings, and replay the scenario from a saved ZIP in a fresh library. A separate reviewer should repeat the installation and study without coaching. Preserve the historical results and document differences in software and input evidence.

A candidate remains under review while any of these checks are missing. Review artifact contents, viewer notices and license files again if the source changes. Publication requires a separate decision.

## Automation

Verify Core runs one Ubuntu job on Python 3.12 for pull requests that change code, tests, dependencies, packaging or the workflow, and on manual requests. It installs Core with Studio, runs Ruff lint and executes pytest. Pushes and documentation-only pull requests skip CI. Keep browser checks, type checking, formatting and distribution review local. Record cross-platform results separately.

Record actual results, skipped platforms, native launcher checks and artifact hashes in the review. Review the exact tagged commit, release metadata, license, dependency changes and deployment approvals before any publication. Publication requires separate owner approval. For 0.0.6, attach the two verified files to the GitHub release for the protected tag. The repository owner dispatches release.yml on that tag with the reviewed SHA-256 digests. The tag-restricted pypi environment uses OIDC to upload those exact files. Recheck both public hashes and install from the index in a fresh environment.

## Extension acceptance

Follow the [processing walkthrough](../examples/processing/README.md) in a fresh Studio installation. Run `python tests/model_browser.py --python PATH_TO_INSTALLED_PYTHON` with the model installed. Verify version 1 inputs after upgrade from 0.0.3 and retain the original library. Remove the example, reopen and export the snapshot, and confirm that recalculation requires explicit activation. Have a separate reviewer reproduce the two decisions from the written instructions before publishing. Record the environment, artifact hashes, discrepancies, assistance and outcome. Retain the reliability log with the final verdict and process exit code.

## Published baseline

[Core 0.0.1](https://pypi.org/project/theatryx/0.0.1/) is available as a wheel and source distribution on PyPI. Its published wheel SHA-256 is `6a535832012c05ba42a4f5e950fd59c823b60270c09f1e726994fabbf7d656e9` and source SHA-256 is `0435e64f94f0dcfe15254645020f3bac50d65dbb62c00ca38d183d7f41531183`. The historical pre-license review refers to different artifacts. Preserve the exact revision and package digest with a study.

## Integrated Studio checks

Run these from the source distribution using a browser test environment with Playwright and an installed Edge browser. Supply the isolated Studio interpreter under test. Use an equivalent Chromium channel when necessary.

```shell
python tests/workflow_browser.py --python PATH_TO_PYTHON --architecture --decisions --equipment --workbench
python tests/studio_reliability.py --python PATH_TO_PYTHON
python tests/studies_browser.py PATH_TO_PYTHON msedge
python tests/studio_browser.py --python PATH_TO_PYTHON --channel msedge --screenshots build/screens
```

The routine reliability check injects a recoverable connection failure and a persistent failure, then starts three isolated Studio servers. It checks saving and reopening on each launch. On the last launch it performs three save and reopen cycles and runs an analysis between cycles. The check waits for responses and visible results. Pass `--launches` or `--cycles` to increase the counts for a focused investigation.

A sustained run is optional. Use it when investigating a problem such as a disconnect after prolonged use or increasing memory usage. Pass `--minutes 120` for two hours on the final launch. To reproduce the older release exercise, add `--launches 30 --minutes 120`. Record duration and scope separately from routine results.

Keep the log. Inspect failed requests, disconnects and timing separately from the intentional fault cases. Verify the displayed values against the installed examples before updating the website. Include the website revision and build and browser results with every user-facing review. Deploy only after the matching release and separate approval.


## Regression of 0.0.5 verification

Review [the fidelity reference matrix](../verification/fidelity.md) and run the licensed reference scripts on a Windows host. Measure the upgraded regional-both case separately using the same 120 s median and 2 GiB peak thresholds. Run tests/fidelity_browser.py with --python pointing to the installed Studio interpreter and the separately enabled processing example. Verify both readiness margins, contact discrepancies, explicit exclusions, original study hashes and exported evidence. A successful installation alone does not establish numerical agreement.

## Trade acceptance

Install the reviewed processing wheel separately. Run `python tests/trade_browser.py --python PATH_TO_INSTALLED_PYTHON --channel msedge`. Check both enrollment through Study setup and the trade library in a disposable workspace.

Run `python -I verification/scale_suite.py trade-times.jsonl trade-image trade-robustness trade-regional`. Five fresh processes per case must stay below 2 GiB peak each with median limits of 30, 120 and 360 seconds respectively. Report refinement time separately.

Run `python -I verification/trades006.py --case trade-image --evidence image` with the installed Studio interpreter. Repeat for trade-boundary, trade-robustness, trade-network and trade-regional, each with a new output directory. The script explicitly loads the reviewed processing example for the applicable cases. Require CLI and SDK equality, exact replay and comparison of both refined grids. See [expected decisions](TRADES.md).

Before publication the owner must reproduce the image, boundary and uncertainty cases on a second machine. Keep wheel and source hashes, processing build, environment, results and discrepancies. Record independent engineering review as an alpha milestone. Separate owner approvals apply to public source, package publication and website promotion.
