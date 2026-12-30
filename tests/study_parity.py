"""Run with a clean installation and Python -I, outside the source import path."""

import io
import json
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

import theatryx
from theatryx.cli import main
from theatryx.studio import (
    campaign,
    example,
    examples,
    generate_route,
    load_scenario,
    plan,
    run_analysis,
)


def cli(*args):
    out = io.StringIO()
    with redirect_stdout(out):
        assert main(["scenario", *map(str, args)]) == 0, args
    return json.loads(out.getvalue())


def check():
    assert Path(theatryx.__file__).is_relative_to(sys.prefix)
    assert cli("examples") == examples()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for row in examples():
            key = row["id"]
            for v in (False, True):
                path = root / f"{key}-{v}.yaml"
                cli("examples", key, "--output", path, *(["--variant"] if v else []))
                study = example(key, v)
                assert load_scenario(path) == study
                detail = "summary" if key in {"regional480", "robustness25"} else "full"
                report = run_analysis(study, "opportunities", detail=detail)
                actual = cli("run", path, "--analysis", "opportunities", "--detail", detail)
                assert actual["scenario"] == report["scenario"]
                for section in ("result", "coverage"):
                    assert actual[section]["steps"] == report[section]["steps"], key
                if study.engineering and study.engineering.requests:
                    result = cli("plan", path, "--analysis", "opportunities", "--detail", detail)[
                        "plan"
                    ]
                    reference = plan(report)
                    assert (
                        result["tasks"] == reference["tasks"]
                        and result["deliveries"] == reference["deliveries"]
                    )
            print(key, "baseline and variation passed", flush=True)
        spec = {
            "count": 3,
            "seed": 74,
            "variables": [{"path": "facilities.coast.minimum_elevation_deg", "low": 5, "high": 20}],
        }
        spec_file = root / "spec.json"
        spec_file.write_text(json.dumps(spec))
        assert cli(
            "campaign",
            root / "campaign-False.yaml",
            "--analysis",
            "opportunities",
            "--spec",
            spec_file,
        ) == campaign(example("campaign"), "opportunities", spec)
        route = example("aircraft").engineering.platforms["aircraft"].route
        spec = dict(
            seed=3,
            start=route[0].model_dump(),
            end=route[-1].model_dump(),
            limits={"kind": "aircraft"},
        )
        spec_file.write_text(json.dumps(spec))
        assert cli("route", spec_file) == generate_route(spec).model_dump()
        print("Installed campaign and route passed")


if __name__ == "__main__":
    check()
