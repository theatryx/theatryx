# Post-delivery models in Studio

The [standalone processing exercise](../examples/processing/README.md) builds a local wheel, adds a requirement and checks removal. All 22 built-in studies work without extensions.

## Author a package

Use an ordinary Python distribution with its own name, an explicit compatible `theatryx[studio]` version range and one entry point in `theatryx.post_delivery.v1`. Its name must equal the capability ID. Point directly to the declared Capability object. Use a unique top-level module or regular package installed by that wheel. Review all Python and native dependencies before installation. This is trusted, in-process execution without isolation. Do not use editable installations.

* Import DeliveryInputs from theatryx.studio.extensions. The delivery port carries one DeliveryEvidence version 1 per applicable request per design. Times are UTC with Z, volumes are decimal MB and object references are scenario IDs. No coordinate transformation occurs.
* Report request, platform and receiver identity through the existing evidence fields. Check acquisition_start, acquisition_end, collected_mb, delivered_mb, complete, completion_utc, deadline and reason. Handle rejected and partial requests explicitly. The scheduler supplies its actual plan. Model output cannot alter acquisition, transfer or scheduling.
* Use strict Contract fields with lower-case identifiers. Parameters support numbers, booleans, Literal choices and bounded strings. Declare a title, description and a unit in json_schema_extra for each number, including "1" for dimensionless quantities. Declare uncertainty and applicability in limitations. Output fields are flat scalar values, optionally nullable. An optional numeric minimum_check offers a suggested inclusive minimum in Study setup. Users must add it explicitly.
* Declare exact package version, assumptions, limitations, verification, dependency distribution names and SPDX license. Test independently at boundaries and failure cases. Read the example implementation for the complete declaration. Supply no scripts or markup to the browser.

## Explicit registration

Use the repeatable `--enable-model DISTRIBUTION` on studio or study. Only the host enables code. Enabling makes a package available, while adding it to a study selects it for execution. The SDK equivalent follows.

```python
from theatryx.studio import Study, example_study, run_study
from theatryx.studio.extensions import load_models

models = load_models(["theatryx-example-processing"])
selection = models.select("processing", {"processing_s": 300.0})
data = example_study("delivery").model_dump()
data.update(version="2", models=[selection.model_dump()])
data["requirements"].append(
    dict(
        name="Ready by deadline",
        field="margin_s",
        op=">=",
        limit=0.0,
        query=dict(provider="model.processing", field="margin_s", statistic="min"),
    )
)
study = Study.model_validate(data)
result = run_study(study, models=models, detail="summary")
assert result.ranking == [["Baseline"]]
```

A host can also call ModelRegistry.register with a reviewed Capability, distribution name, version and implementation digest. That host is responsible for verifying those supplied values. Keep the registry fixed for the session. Installed entry-point loading fingerprints wheel-owned runtime files, package metadata and entry points. Preserve the original wheel digest separately. Restart after environment changes.

## Evidence and limits

Study and StudyResult version 2 pin the selection and preserve parameters, request inputs and hashes, declaration, environment and rows. Version 1 stays unchanged for built-ins. Use provider `model.<id>` for queries, requirements, objectives, dashboards and exports. The study ZIP includes the complete snapshot. Read and export saved results without loading the model. Changed identities require a new revision or restoration of the exact package. Review results and parameters before sharing.

Full and Summary use the same planner evidence. The limit is eight independent models per study, applied to all delivery requests. Traditional sweeps exclude model selections. [Version 3 trades](TRADES.md) support independent calculations in each trial using the same explicit activation. Model chaining remains unsupported. Cancellation occurs between requests. A model exception aborts the run without saving a successful result. Incomplete reception cannot satisfy a model requirement. Missing measurements remain undetermined. Evidence is for engineering review and carries no authenticity or operational guarantee.
