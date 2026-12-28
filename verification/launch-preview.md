# Public preview candidate · 19 December 2026

This historical review covers the original preview build at version 0.0.2.dev0. It remains unreleased. The [station mask walkthrough](https://theatryx.io/verification/#mask-study) describes the experiment. Local verification covers its staged static files. Public hosting and anonymous repository access are unverified.

The following results and digests describe the earlier builds. See the [current build checks](../docs/RELEASE.md) to verify a new checkout.

## Installation

* Installed the published PyPI 0.0.1 wheel after checking its SHA-256. In an empty directory initialization, validation, CLI execution, the SDK example and the documented requirement package succeeded. The two-of-three verdict and outputs matched the historical website record.
* Built a fresh source distribution and its wheel from a clean Windows checkout using CPython 3.12.10. Both passed strict Twine checks and separate offline clean-install tests. The installed Studio wheel passed dependency checks, 112 tests and offline Edge acceptance. Ruff lint and format, strict mypy and JavaScript syntax passed. The installed source files matched the checkout bytes.
* Source SHA-256 `d61e12385527238644b5218c80a195d24ef94f2a9035923abd8e4b90079f6ef7`. Wheel SHA-256 `46cf73c2d6577b7aee6346274726179982e0052debc13a7f0132e69f57e049be`. The installed Python source fingerprint is `696634032f7b68db6e94c7a9c993d13b460af4401417740c829b0b0cb4dc0d22`.
* A fresh Windows checkout initially changed source hashes through line-ending conversion. Text checkouts now use LF. Always check the revision and hashes recorded in each historical example.

## Reproduction

The packaged example runs from 00:00 to 03:00 UTC on 1 January 2025. It uses two-body motion, final Earth orientation, independent ideal tracking, model 1, 60 s samples, 20 s searches and 0.1 s boundary tolerance. Changing the Atlantic field station mask from 5° to 20° reduced Surveyor visibility from 1,033.476562 s to 409.023438 s. The SDK and installed CLI agreed on both runs, both affected pairs and the 624.453124 s loss. See [the underlying test](../tests/test_studio_comparison.py) and [limitations](studio-review.md).

A clean site build reproduced all 44 served and configuration files byte for byte. Local Edge checks at 390 and 1440 pixels covered ten pages, a simulated 404 response, keyboard interaction, sample selection, chart proportions, simulated clipboard and fallback behavior, and 42 local targets. The CLI and SDK reproduced the historical coastal and short-pass numerical outputs. Their recorded environments remain tied to their original revisions.

Hosted CI, native macOS and Linux launchers, independent user reproduction, and production routing remain open. STK 13 compatibility is unverified. This installation review does not establish operational validity, acquisition or delivery.
