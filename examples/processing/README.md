# Is the product ready before the deadline?

This separate distribution is an optional exercise for Theatryx Studio 0.0.4. It runs locally with your account's permissions. Review the source and dependencies before building and enabling it. A saved study cannot enable code.

## Install and reproduce

Start in a fresh Python 3.12 environment in the Core source tree. Use the matching tagged source or extract the matching source distribution. During candidate review, substitute the supplied Core wheel for the first command.

```sh
python -m pip install "theatryx[studio]==0.0.4"
python -m pip wheel --no-deps ./examples/processing -w model-wheels
python -m pip install ./model-wheels/theatryx_example_processing-0.1.0-py3-none-any.whl
python -m pip check
theatryx studio --enable-model theatryx-example-processing --library processing-library
```

1. **Browse examples → Downlink station selection → Review requirements**. Choose **Add Ground processing** and **Add requirement · Ready by deadline**. The minimum deadline margin over requests must be at least zero seconds. Keep the separate 60 MB requirement.
2. Select Summary and **Save definition** as `processing.json`. Run the study. Inspect the baseline, switch to Alternative and identify why the product is unavailable. In Data Explorer select Ground processing. Export the native rows and a study ZIP.
3. Edit the study. Increase processing from 300 to 480 seconds, choose Full and rerun. Compare the new and previous margins. Reopen the original in Saved studies.
4. Stop Studio, then reproduce the first run from the directory containing the definition. Use unused output names.

```sh
theatryx study --file processing.json --detail summary --enable-model theatryx-example-processing --out result.json
theatryx data result.json --case 0
python -m pip uninstall -y theatryx-example-processing
theatryx data result.json --case 0 --out retained.zip
theatryx studio --library processing-library
```

Verify the saved results and exports remain readable. Rerunning requires the matching enabled model. Share the exact reviewed wheel and SHA-256 with reviewers. A rebuild with different bytes may require an explicit new revision. Never relabel an existing snapshot.

## Check your results

The synthetic survey collects 60 MB at 8 Mbit/s over 60 seconds. A constant 5 Mbit/s needs 96 seconds of transfer. The baseline finishes at 00:02:37.064358 UTC on 1 January 2025. The Alternative receiver gets no usable transfer before 00:10. Processing starts only on complete delivery. No product readiness time is inferred from partial data.

| Delay | Baseline ready UTC | Deadline margin | Baseline |
| --- | --- | ---: | --- |
| 0 s | 00:02:37.064358 | +442.935642 s | PASS |
| 300 s | 00:07:37.064358 | +142.935642 s | PASS |
| 480 s | 00:10:37.064358 | −37.064358 s | FAIL |

An incomplete reception fails the delivery requirement and leaves readiness undetermined. Treat this as a calculation exercise. There is no queueing, shared processor, real sensor validation or uncertainty distribution. A hand case in `test_processing.py` checks UTC day rollover and equality. Run it with pytest after installing both packages.
