# Contributing to Theatryx

Start with [requirements](docs/REQUIREMENTS.md), [architecture](docs/ARCHITECTURE.md), [package specification](docs/PACKAGE_SPEC.md) and the relevant verification notes. Work on a branch. Keep the compiler domain-neutral. Use synthetic examples you have permission to share and follow the [community guidelines](CODE_OF_CONDUCT.md).

Activate an isolated environment in the checkout. The pinned reference runtime is CPython 3.12.10.

```shell
python -m pip install -c requirements/reference.txt -e ".[dev,studio]"
python -m pytest -q
ruff check .
ruff format --check .
mypy
```

A first contribution could add an independent numerical case, improve a failure message or [register a requirement check](docs/PACKAGE_SPEC.md#add-a-requirement-check). For a new calculation provide named input and output contracts, units, coordinate frames, timescale, exact model version, assumptions, limits, independent sources and negative cases. Explain dependency licenses, installation and offline behavior. Retain prior model semantics for saved studies.

Describe what a reviewer can reproduce, the checks you ran and any uncertainty. Include the CLI, SDK and browser paths affected. Test the [distribution](docs/RELEASE.md) if packaging or user behavior changes. Identify any website impact in your pull request. Maintainers coordinate the companion update and record its revision. Website source access is unnecessary to contribute to Core.

Never submit credentials, customer or employer materials, private studies, restricted data, third-party installers or unredacted logs. Use [private reporting](SECURITY.md) for vulnerabilities. Maintainers handle releases and changes to project governance.
