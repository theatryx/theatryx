"""Recorded settings and inputs must explain a coverage comparison."""

import json
from importlib.resources import files
from pathlib import Path

import pytest

from theatryx.cli import main
from theatryx.studio import Scenario, read_scenario, run_analysis
from theatryx.studio.reports import compare_runs
from theatryx.studio.server import Library


def coastal() -> Scenario:
    return read_scenario(files("theatryx.studio").joinpath("example.scenario.yaml").read_bytes())


def test_mask_changes_both_pairs_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scenario = coastal()
    baseline = run_analysis(scenario, "opportunities")
    d = scenario.model_dump()
    d["facilities"]["coast"]["minimum_elevation_deg"] = 20
    candidate = run_analysis(Scenario.model_validate(d), "opportunities")
    diff = compare_runs(baseline, candidate)
    from theatryx.studio.models import Interval

    for target in ("surveyor", "coast"):
        spans = diff["lost_intervals"][target]
        assert spans
        assert sum(Interval.model_validate(span).seconds for span in spans) == pytest.approx(
            diff["result"]["steps"]["compare"]["output"]["targets"][target]["lost_seconds"]
        )
    assert diff["changed_settings"]
    rows = diff["engineering_changes"]
    assert len(rows) == 2
    assert {r["pairs"][0]["target"] for r in rows} == {"coast", "surveyor"}
    for row in rows:
        assert row["field"].endswith(".minimum_elevation_deg")
        assert (row["before"], row["after"], row["unit"]) == (5, 20, "deg")
    assert diff["result"]["steps"]["compare"]["output"]["targets"]["surveyor"][
        "lost_seconds"
    ] == pytest.approx(624.453124, abs=0.001)
    db = Library(tmp_path)
    a, b = db.record("Original", baseline), db.record("Modified", candidate)
    assert main(["scenario", "compare", a, b, "--library", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out) == diff


def test_pair_order_inputs_and_missing_membership() -> None:
    scenario = coastal()
    baseline = run_analysis(scenario, "opportunities")
    d = scenario.model_dump()
    analysis = d["analyses"]["opportunities"]
    analysis["sensors"].reverse()

    def diff():
        return compare_runs(baseline, run_analysis(Scenario.model_validate(d), "opportunities"))

    assert diff()["engineering_changes"] == []
    d["sensors"]["camera"]["mount"]["steering_limit_deg"] = 25
    (change,) = diff()["engineering_changes"]
    assert change["field"] == "inputs.mount_camera.steering_limit_deg"
    assert change["pairs"] == [{"sensor": "camera", "target": "coast"}]
    analysis["sensors"] = ["camera"]
    changed = diff()
    assert any(
        c["change"] == "removed" and c["field"] == "pairs.telescope.surveyor"
        for c in changed["engineering_changes"]
    )
    assert changed["result"]["steps"]["compare"]["output"]["targets"]["surveyor"] is None
    analysis["interval"] = {"start": "2025-01-01T00:00:01Z", "end": "2025-01-01T00:10:00Z"}
    assert diff()["interval"] == analysis["interval"]
