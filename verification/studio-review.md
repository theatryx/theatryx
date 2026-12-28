# Studio observation review · 19 December 2026

Windows development candidate, version `0.0.2.dev0`. See the [replay instructions and limits](../docs/STUDIO.md#review-a-comparison-and-refine-an-observation). This build is unreleased.

## What changed in a study

* Raising the coastal mask from 5° to 20° removed 624.453124 s of Surveyor coverage. The comparison reports both affected sensor and target pairs, the two values and their units. SDK and CLI comparisons agreed. Changes in pair order alone produced no engineering difference. Cases also covered a steering limit, a missing target and a restricted interval.
* The short-pass case uses the first 600 s of the coastal example from 2025-01-01 00:00 UTC, a 59.7° mask, telescope tracking Surveyor, 1 s samples and 0.1 s root tolerance. The default model preserves the separate search grid. With a 20 s search it found no interval despite nine observable samples. It now warns about this discrepancy. Model 2 includes the sample times and found one 8.5625 s interval. The table gives detected duration in seconds from the earlier grid check. The final installed build reproduced the 20 s regression and the model 2 download.

| Search spacing in seconds | Model 1 | Model 2 |
| ---: | ---: | ---: |
| 20 | 0 | 8.5625 |
| 10 | 8.59375 | 8.5625 |
| 5 | 8.59375 | 8.5625 |
| 1 | 8.5625 | 8.5625 |

The comparison identifies changed windows when the search spacing alone changes. Repeat with finer grids and inspect the boundaries. Both models can miss events between evaluations. Finite root tolerance can give a tangent contact an apparent duration. The analytic tests exercise a two-second pass, a two-second gap and an isolated contact. These results verify numerical behavior for specific inputs. They do not validate an operational sensor.

* Regenerated the four [Orekit fixtures](studio_reference.py) with Orekit 13.1.9 and matched the checked-in data. In the earlier grid check the largest measured absolute model 2 boundary difference was 0.034 s rounded to milliseconds. Both model paths passed the four reference tests with a 0.1 s boundary tolerance and a 0.1 m position tolerance.
* For GP and TLE data the inspector compares the scenario endpoints to the element epoch. Analysis uses its effective interval. The browser case checked the signed day offsets for Vallado case 00005 before undoing the edit. The interval is intentionally far from the epoch. Never use this case as evidence of long-term SGP4 accuracy.
* The Python source digest identifies installed Theatryx Python files. Archive hashes below identify the exact reviewed packages. Inspect the model, data and environment fields separately when reproducing a study.

## Installation and replay

CPython 3.12.10 on Windows x64. 112 tests passed with a fresh pytest temporary directory. Ruff lint, formatting, strict mypy and JavaScript syntax checks passed. Built a source archive and then its wheel. Both passed strict Twine and separate offline clean installations, including the CLI sample with two visible points out of three. The Studio wheel installation passed dependency checks. Edge exercised offline authoring, pinned model selection, engineering comparison, TLE review, fixture-based catalog import, playback, export and saved-run replay.

| Artifact | SHA-256 |
| --- | --- |
| theatryx-0.0.2.dev0-py3-none-any.whl | `52fb7b16aebcf8ad132534496379ee04ccea753c452b66f2a619470a0066ce41` |
| theatryx-0.0.2.dev0.tar.gz | `88069327047a995b0186836cef58a23e9718f97ecd5d5ba3db7f8002f69ac98a` |

[Studio evidence](https://theatryx.io/studio/) accompanies this review. The six-page build passed. Tested at 390 and 1440 pixels, including keyboard focus, sample selections, the editable inquiry and 35 local resources, links and downloads. Installed SDK and CLI agreed on the short-pass result and matched the historical coastal pair and coverage outputs. The older case retains its original revision.

## Reproducing the performance baseline

From this checkout use a separate interpreter with the reviewed Studio wheel installed. Run each command in its own process.

```shell
python -I verification/studio_benchmark.py --case coastal
python -I verification/studio_benchmark.py --case walker35
python -I verification/studio_benchmark.py --case regional
python -I verification/studio_benchmark.py --case stress
```

Each command prints JSON. Timing covers run_analysis, excluding interpreter startup, scenario generation and final JSON serialization. Model 1 uses 60 s samples, a 20 s search and 0.1 s tolerance. Only the three-hour two-pair case completed. The one-day 35-, 480- and 1,000-pair cases all returned `analysis_size` and exited with status 1 at the 200,000 estimated evaluation limit. Keep these errors visible. No larger-study throughput can be inferred. The utility and this review do not change runtime behavior.

Native macOS and Linux launcher checks, the hosted CI matrix, an STK 13 vendor-authored case and independent reproduction remain open. Live catalog availability was outside this offline test.
