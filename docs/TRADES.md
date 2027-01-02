# Advanced trade studies · 0.0.7

See [Engineering review](ENGINEERING.md) for navigation, verification scope and the export migration. The original trade definitions use schema 3.

## Compare alternatives in Studio

Install the Studio extra from the matching wheel and start `theatryx studio`. Open **Trade studies** or **Browse examples → Advanced trade studies**. All example inputs are synthetic. The network, camera delivery and regional exercises work without extensions.

1. **Define** the question. Start with Ground network sizing or select **Explore trade** in Study setup for a mission with mandatory requirements. Add additional designs and provider-based checks in Study setup first. Use comparable object IDs, units, analysis and UTC intervals. Keep the original saved study.
2. **Variables** lists controlled values separately from operating uncertainty. A grid takes every combination of the entered values for each named architecture. Filter for a numeric field, check its unit, choose explicit values or even spacing including endpoints. Select multiple fields with Ctrl or Shift to set each to the same value. The battery example links capacity to initial charge. UTC fields take offsets in seconds. Platform count takes the first N unique sensor platforms in the original selection order.
3. **Requirements** preserves mandatory and advisory checks. Edit thresholds and choose min or max for each desired comparison objective. A measured objective is the median across all trials and requires complete measurements. Each requirement name refers to its measured value. For example, Ready by deadline measures the signed readiness margin in seconds. Joint compliance measures the percentage of trials meeting every mandatory requirement together. Limits are inclusive and use unrounded data.
4. **Run** previews total work, highest individual load, detail, trial count and configurations. Review before launching. Summary retains compact decision evidence. Use Full for requirements needing individual samples. Progress shows the active design. Cancellation abandons the calculation and leaves earlier snapshots intact.
5. **Compare** links plot points and sortable rows to trial evidence. Change the comparison design, inspect failed limits and replay a trial into Mission Results. Try a new acceptance threshold below the table. Reassessment creates a new provisional comparison from the same measurements. Changes to physics, schedules, inputs or model parameters require a new run.
6. **Verify** reruns every trial twice at finer resolution. **Data Explorer** offers design, input, trial, objective, requirement, Pareto, sensitivity, uncertainty, convergence and model rows. Filter by design and export the entire selection as CSV, JSON, SVG, HTML or ZIP. Install the reports extra for Excel, Parquet, PDF and PNG. ZIP always includes the full evidence, definition, verification, tables and replay commands. Extract trade.json to reopen the snapshot in Trade library. Keep the file in a trusted location. Its fingerprint detects edits and provides no assurance of authorship.

An engineer may save a selection and rationale. The software never selects a winner. Each selection or verification creates another snapshot. Reassessment clears previous selections and invalidates verification when the decision rules change.

## Reproduce the design decisions

**Ground network sizing** tests one or two stations at 5, 10, 15 and 20 degrees minimum elevation. The 5 degree two-station option should meet all three original limits. Select the heatmap to inspect both input dimensions. A response surface shows observed cells at the selected values of other variables. A paired change compares adjacent axis values with all other controls fixed. A bracket marks a change in overall compliance at those tested values. Do not interpolate a physical boundary from it.

**Image to analyst deadline** requires the separately installed [processing example](EXTENSIONS.md). Review the package first. Launch with `theatryx studio --enable-model theatryx-example-processing`. Two receiving stations, 50 and 100 mm cameras and 37, 40, 43 and 46 dBm transmitters give 16 combinations. The optical model enforces 55 m central ground sampling. Deliver 60 MB by 00:10 UTC on 1 January 2025 and finish 300 seconds of processing by that deadline.

The baseline site and 100 mm lens provide two expected Pareto alternatives. At 40 dBm the readiness margin is about 45 seconds. At 43 dBm it is about 62 seconds. The discrete link rate table gives 46 dBm the same completion time as 43 dBm. At 37 dBm only about 51.98 MB arrive and the readiness time is missing. Compare a 60 second minimum margin, then change the processing input to 345 seconds and verify. The 40 dBm option changes verdict across grids. Transmitter output is a radio parameter. Electrical consumption and hardware cost require separate models. The optional Camera and downlink example checks delivery alone.

**Processing uncertainty** tests the three delivery-capable options using the same 25 draws from an illustrative 300–380 s uniform distribution with seed 42. Expect 15, 21 and 21 on-time trials. Compare minimum joint compliance of 60%, 80% and 85%. These are observed fractions under declared assumptions. They do not establish operational reliability.

**Regional mission sizing** executes the four 480-pair days sequentially. Linked battery capacity and starting charge are 15 or 20 Wh. Each platform has 100 or 150 MB of storage. Expect totals of 0, 0, 1,440 and 1,440 MB against 2,880 MB. Inspect reserve rejections. Verification should report the additional contact on both refined grids, with 1,155 then 1,156 windows. The [engineering comparison](FIDELITY.md) explains the approximately 14.418 s opportunity.

## Decision conventions

Any mandatory failure fails a trial. Missing required evidence otherwise leaves it unresolved. Compare passing trials divided by all planned trials against the requested percentage. If even assigning all unresolved trials to pass would miss the threshold, the design is infeasible. If unresolved outcomes could change compliance or an objective is unavailable, it is undetermined. Incomplete transfers have no processing margin. Execution errors remain visible. An alternative dominates a feasible design when it is at least as good on every objective and strictly better on one. Equal vectors tie. All objectives count even on a two-axis plot.

Draws are independent across uncertainty fields. Supply the unit, source or rationale, illustrative flag and applicability. A bounded normal rejects draws outside its bounds, with at most 100 attempts per draw. Discrete choices use equal probability per entry. Draws follow Python Random in declared variable order, once per trial index across every design. Replays use the stored values. Percentiles use linear interpolation among available measurements. Rank correlation uses average ranks for ties and is omitted for discrete inputs, fewer than three draws, incomplete data or constant series. Association alone cannot establish causality.

Numerical verification halves the sampling step, event search and boundary tolerance twice. A changed pair count, set of completed deliveries, mandatory verdict, pass count or Pareto classification makes the comparison inconclusive. Inspect signed margins on each grid. Up to eight changed pairs receive shifted probes. Unavailable runs prevent complete verification. Stability on three grids cannot establish flight accuracy.

## Interfaces and limits

TradeStudy and TradeResult use version 3. A definition contains a v1 or v2 base Study, controlled axes with names, paths, native units and values, optional uncertainty, seed, trial count, joint compliance threshold, goals and detail. Repeated paths, unknown units, nested campaigns, incompatible or duplicate configurations fail preflight. Summary is the default. Up to 30 variables, 100 designs across architectures, 100 trials per design and 1,000 total trials are allowed. Each sequential run retains the normal study and engine limits. Verification is a separate workload. Work is local and cancellable. Large Full replays may require a smaller study.

```shell
theatryx trade preview --example network --out network.json
theatryx trade run --file network.json --out result.json
theatryx trade compare result.json --compliance-pct 90 --out alternative.json
theatryx trade replay result.json --index 0 --detail full --out trial.json
theatryx trade verify result.json --out checked.json
theatryx trade export checked.json --provider requirements --out checks.csv
theatryx trade export checked.json --out evidence.zip
```

Use a fresh output filename. The other example IDs are delivery, image, robustness and regional. For image and robustness, add `--enable-model theatryx-example-processing` to preview, run, replay and verify. Use `--limits` or `--goals` with a JSON object, or `--select` with a design label and `--reason` to record a choice. Loading a file never enables code. Model identities and dependency pins must match for recomputation.

```python
from theatryx.studio import (
    trade_example, preview_trade, run_trade, compare_trade, verify_trade,
    query_trade, replay_trade, export_trade,
)

spec = trade_example("network")
print(preview_trade(spec))
result = run_trade(spec)
print(query_trade(result, "pareto"))
alternative = compare_trade(result, limits={"Longest blackout": 70})
checked = verify_trade(alternative)
trial = replay_trade(result, 0, detail="full")
archive = export_trade(checked, "zip")
```

Pass the explicitly populated model registry as `models=` when required. Progress callbacks and cancellation predicates use the existing study conventions. The definition, materialized trial changes, software environment, model evidence and result digests travel together.
