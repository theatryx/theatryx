"""Freeze and compare the historical SDK outputs without environment-dependent fields."""

import hashlib
import json
import sys
from pathlib import Path

from theatryx.studio import Study, example_study, examples, run_study


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def cases():
    for item in examples():
        yield item["id"], example_study(item["id"])
    for path in sorted(Path(sys.argv[1]).glob("regional-*.json")):
        yield path.stem, Study.model_validate_json(path.read_bytes())


def check():
    records = {}
    for key, study in cases():
        result = run_study(
            study, detail="summary" if key.startswith(("regional", "robustness")) else "full"
        )
        rows = []
        for case in result.cases:
            rows.append(
                {
                    "verdict": case.status,
                    "checks": case.checks,
                    "events": digest(case.report["result"]["steps"]),
                    "schedule": digest({k: v for k, v in case.schedule.items() if k != "evidence"}),
                    "schedule_steps": digest(case.schedule.get("evidence", {}).get("steps")),
                    "schedule_inputs": digest(
                        case.schedule.get("evidence", {}).get("input_sha256")
                    ),
                    "trials": digest(
                        [(r.get("metrics"), r.get("error")) for r in case.batch.get("runs", [])]
                    ),
                    "delivered_mb": case.schedule.get("delivered_mb"),
                }
            )
        records[key] = dict(inputs=digest(study.model_dump()), ranking=result.ranking, results=rows)
        print(key, [r["delivered_mb"] for r in rows], flush=True)
    assert len(records) == 25
    dest = Path(sys.argv[2])
    if dest.exists():
        old = json.loads(dest.read_bytes())
        assert records == old, [k for k in records if records[k] != old.get(k)]
    else:
        dest.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    check()
