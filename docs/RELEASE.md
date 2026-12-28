# Verify a development distribution

Run the [development checks](../CONTRIBUTING.md) in an isolated environment. Use an empty output directory for each candidate. From the checkout run

```shell
python -m build
python -m twine check --strict dist/*
python tests/smoke_dist.py dist/theatryx-0.0.2.dev0-py3-none-any.whl
python tests/smoke_dist.py dist/theatryx-0.0.2.dev0.tar.gz
```

The build produces a source distribution and builds the wheel from it. Inspect both inventories and third-party notices. Each smoke test installs outside the checkout, exercises the CLI and reproduces the sampled verdict. For an offline test supply `--wheelhouse PATH`. Install the Studio extra from the wheel in another clean environment and run `python tests/studio_browser.py --python PATH_TO_INSTALLED_PYTHON` with Playwright and Chromium available to the test harness.

Verify Core runs one Ubuntu job on Python 3.12 for pull requests that change code, tests, dependencies, packaging or the workflow, and on manual requests. It installs Core with Studio, runs Ruff lint and executes pytest. Pushes and documentation-only pull requests skip CI. Keep browser checks, type checking, formatting and distribution review local. Record cross-platform results separately.

Record actual results, skipped platforms, native launcher checks and artifact hashes in the review. Review the exact tagged commit, release metadata, license, dependency changes and deployment approvals before any publication. This preview includes verification CI only. No publishing workflow is included. Publication requires separate owner approval. A development source preview has no separate PyPI release.

## Published baseline

[Core 0.0.1](https://pypi.org/project/theatryx/0.0.1/) is available as a wheel and source distribution on PyPI. Its published wheel SHA-256 is `6a535832012c05ba42a4f5e950fd59c823b60270c09f1e726994fabbf7d656e9` and source SHA-256 is `0435e64f94f0dcfe15254645020f3bac50d65dbb62c00ca38d183d7f41531183`. The historical pre-license review refers to different artifacts. Preserve the exact revision and package digest with a study.
