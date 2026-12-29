"""Acceptance cases for the packaged Studio library."""

import pytest

from theatryx.errors import MissionError
from theatryx.studio import read_scenario, run_analysis, scenario_yaml
from theatryx.studio.studies import example, examples


def coverage(study, variant=False):
    scenario = example(study, variant)
    assert read_scenario(scenario_yaml(scenario).encode()) == scenario
    result = run_analysis(scenario, "opportunities")
    return result["coverage"]["steps"]["coverage"]["output"]["targets"]


def test_library():
    assert len({e["id"] for e in examples()}) >= 6
    with pytest.raises(MissionError):
        example("../example")
    assert all(x["covered_seconds"] for x in coverage("first").values())
    for name, target, direction in [
        ("camera", "coast", 1),
        ("short", "surveyor", 1),
        ("mask", "surveyor", -1),
        ("network", "surveyor", 1),
        ("revisit", "coast", 1),
    ]:
        a, b = coverage(name)[target], coverage(name, True)[target]
        assert (b["covered_seconds"] - a["covered_seconds"]) * direction > 0
        if name == "short":
            assert a["covered_seconds"] == 0
            assert b["covered_seconds"] == pytest.approx(8.5625, abs=0.1)
        if name == "revisit":
            assert b["longest_gap_seconds"] == pytest.approx(a["longest_gap_seconds"])
        if name == "network":
            assert b["longest_gap_seconds"] < a["longest_gap_seconds"]
