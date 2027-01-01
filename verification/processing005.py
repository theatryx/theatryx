"""Explicitly enable the separately installed example for the image decision."""

import sys
from pathlib import Path

from theatryx.studio import Study, fidelity_study, run_study, verify_study
from theatryx.studio.extensions import load_models


def main(root):
    models = load_models(["theatryx-example-processing"])
    for delay in (300, 480):
        raw = fidelity_study().model_dump()
        raw.update(
            version="2", models=[models.select("processing", {"processing_s": delay}).model_dump()]
        )
        raw["requirements"].append(
            dict(
                name="Ready by deadline",
                field="margin_s",
                op=">=",
                limit=0.0,
                query=dict(provider="model.processing", field="margin_s", statistic="min"),
            )
        )
        study = Study.model_validate(raw)
        full = run_study(study, models=models)
        summary = run_study(study, models=models, detail="summary")
        assert full.ranking == summary.ranking
        check = verify_study(summary, models=models)
        assert check.status == "verified", check.issues
        assert full.ranking == ([["Baseline / 100 mm"]] if delay == 300 else [])
        for a, b in zip(full.cases, summary.cases, strict=True):
            assert a.checks == b.checks
            print(delay, a.name, a.status, a.checks[-1]["actual"])
        root.mkdir(exist_ok=True, parents=True)
        for suffix, data in [("", study), (".result", summary), (".verification", check)]:
            (root / f"image-{delay}{suffix}.json").write_text(
                data.model_dump_json(indent=2), encoding="utf8"
            )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
