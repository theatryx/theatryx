"""Run separately bounded synthetic studies with a common report."""

import json
import sys
from pathlib import Path

from theatryx.studio import run_study
from theatryx.studio.demonstrations import fidelity_study


def main():
    root = Path(sys.argv[1])
    root.mkdir(exist_ok=True, parents=True)
    for stage in sys.argv[2:] or ["combined"]:
        for key in (
            "image",
            "regional-base",
            "regional-storage",
            "regional-power",
            "regional-both",
        ):
            study = fidelity_study(key, stage)
            path = root / (key + "-" + stage)
            path.with_suffix(".json").write_text(study.model_dump_json(indent=2), encoding="utf8")
            result = run_study(study, detail="full" if key == "image" else "summary")
            rows = []
            for c in result.cases:
                s = c.schedule
                trace = [r for data in s["resources"].values() for r in data]
                rows.append(
                    dict(
                        design=c.name,
                        verdict=c.status,
                        acquired=s["completed"],
                        complete=sum(v["complete"] for v in s["deliveries"].values()),
                        delivered_mb=s["delivered_mb"],
                        minimum_wh=min(r["battery_wh"] for r in trace),
                        peak_mb=max(r["storage_mb"] for r in trace),
                        rejected=s["rejected"],
                        completion=[v["completion_utc"] for v in s["deliveries"].values()],
                    )
                )
                print(
                    key,
                    stage,
                    c.name,
                    c.status,
                    s["completed"],
                    s["delivered_mb"],
                    rows[-1]["minimum_wh"],
                    rows[-1]["peak_mb"],
                    flush=True,
                )
            path.with_suffix(".metrics.json").write_text(
                json.dumps(rows, indent=2), encoding="utf8"
            )
            path.with_suffix(".result.json").write_text(result.model_dump_json(), encoding="utf8")


if __name__ == "__main__":
    main()
