"""Acceptance criteria for the one-day desktop studies and bounded execution."""

import pytest

from theatryx import MissionError
from theatryx.studio import (
    DataQuery,
    _preflight,
    campaign,
    example,
    example_study,
    plan,
    query_data,
    run_analysis,
    run_study,
)

ANALYSIS = "opportunities"


@pytest.mark.parametrize(
    "key,pairs,mode",
    [
        ("constellation35", 35, "full"),
        ("regional480", 480, "summary"),
        ("robustness25", 35, "summary"),
    ],
)
def test_frozen_workloads(key, pairs, mode):
    study = example_study(key)
    s = study.designs["Baseline"]
    estimate = _preflight(s, ANALYSIS, detail=mode)
    assert len(estimate["pairs"]) == pairs
    assert estimate["duration_s"] == 86400
    assert estimate["estimated"] == pairs * 5764
    assert s.analyses[ANALYSIS].settings.model_dump() == dict(
        sample_step_s=60, search_step_s=20, tolerance_s=0.1
    )
    if key == "regional480":
        with pytest.raises(MissionError, match="Summary"):
            _preflight(s, ANALYSIS)
    if key == "robustness25":
        assert study.sweep["count"] == 25
        assert (
            campaign(s, ANALYSIS, study.sweep, preview=True, detail=mode)["estimated"]
            == 25 * 35 * 5764
        )


@pytest.mark.parametrize("key", ["first", "short", "delivery", "vehicle"])
def test_summary_preserves_science_and_planning(key):
    s = example(key)
    full = run_analysis(s, ANALYSIS)
    compact = run_analysis(s, ANALYSIS, detail="summary")
    assert compact["coverage"] == full["coverage"]
    assert compact.get("warnings") == full.get("warnings")
    for pair, step in compact["result"]["steps"].items():
        expected = full["result"]["steps"][pair]["output"]
        output = step["output"].copy()
        if not s.engineering:
            assert isinstance(output.pop("sample_conflict"), bool)
        assert output == {**expected, "samples": []}
    if key == "delivery":
        assert plan(compact) == plan(full)


def test_no_false_zero_or_rank_for_omitted_samples():
    result = run_study(example_study("optical"), detail="summary")
    assert not result.ranking
    for case in result.cases:
        assert not case.states and not case.relative
        assert any(check["status"] == "UNDETERMINED" for check in case.checks)
        with pytest.raises(ValueError, match="Full"):
            query_data(case, DataQuery(provider="samples", statistic="count"))


def test_cancel_during_pair():
    updates = []
    with pytest.raises(ValueError, match="cancelled"):
        run_analysis(
            example("first"),
            ANALYSIS,
            progress=updates.append,
            cancel=lambda: any(v["phase"] == "Geometry" for v in updates),
        )


def test_frozen_preview_decisions():
    import gzip
    import json
    from importlib.resources import files

    previews = json.loads(
        gzip.decompress(files("theatryx.studio").joinpath("previews.json.gz").read_bytes())
    )
    fleet, regional, trials = [
        previews[k]["cases"][0] for k in ("constellation35", "regional480", "robustness25")
    ]
    assert fleet["checks"][0]["actual"] == pytest.approx(11925.234374, abs=0.1)
    assert regional["checks"][0]["actual"] == 1440
    assert regional["checks"][0]["status"] == "FAIL"
    assert regional["checks"][1]["actual"] == pytest.approx(9)
    assert len(trials["trials"]) == 25 and trials["failures"] == 0
    assert trials["checks"][0]["actual"] == pytest.approx(28)


@pytest.mark.parametrize("key", ["network", "delivery"])
def test_single_pair_reference(key):
    from theatryx.studio import Scenario

    scenario = example(key)
    batch = run_analysis(scenario, ANALYSIS)
    for name, pair in batch["pairs"].items():
        source = scenario.model_dump()
        source["analyses"][ANALYSIS].update(sensors=[pair["sensor"]], targets=[pair["target"]])
        single = run_analysis(Scenario.model_validate(source), ANALYSIS)
        assert (
            single["result"]["steps"]["pair_1"]["output"]
            == batch["result"]["steps"][name]["output"]
        )


def test_invalid_detail():
    with pytest.raises(ValueError):
        run_analysis(example("first"), ANALYSIS, detail="unknown")


@pytest.mark.parametrize("key", ["first", "network", "short", "delivery", "vehicle"])
def test_block_edges_preserve_results(key, monkeypatch):
    from theatryx.studio import engineering, science

    s = example(key)
    reference = run_analysis(s, ANALYSIS)
    monkeypatch.setattr(science, "BLOCK", 117)
    monkeypatch.setattr(engineering, "BLOCK", 117)
    split = run_analysis(s, ANALYSIS)
    assert split["coverage"] == reference["coverage"]
    for name, step in split["result"]["steps"].items():
        assert step["output"] == reference["result"]["steps"][name]["output"]


def test_shared_state_is_scoped_to_orbit_grid_and_run(monkeypatch):
    import numpy as np

    from theatryx.studio.execution import execution, never, silent
    from theatryx.studio.science import Ephemeris
    from theatryx.studio.trajectories import Trajectory, TrajectoryInputs, provider

    s = example("constellation35")
    calls = []
    original = Ephemeris._rotation

    def counted(self, t):
        calls.append(t.copy())
        return original(self, t)

    monkeypatch.setattr(Ephemeris, "_rotation", counted)

    def track(index):
        return provider(
            TrajectoryInputs(
                interval=s.interval,
                orbit=Trajectory(
                    elements=list(s.satellites.values())[index].orbit, orientation=None
                ),
            )
        )[0]

    t = np.array([0.0, 20.0, 40.0])
    with execution(never, silent, 2):
        first = track(0).state(t)[0]
        assert first is track(0).state(t.copy())[0]
        assert not np.array_equal(first, track(1).state(t)[0])
        assert len(calls) == 1
        assert not np.array_equal(first, track(0).state(t + 1)[0])
        assert len(calls) == 2
    np.testing.assert_array_equal(first, track(0).state(t)[0])
    assert len(calls) == 3


def test_variant_replay_and_progress_cleanup(tmp_path):
    from theatryx.studio.decisions import Study
    from theatryx.studio.server import Library
    from theatryx.studio.study_api import active_job, handle

    lib = Library(tmp_path)
    with active_job({"token": "test"}) as job:
        job.progress(dict(phase="Campaign", completed=1, total=2))
        assert handle(lib, "progress", {"id": "test"})["completed"] == 1
        handle(lib, "cancel", {"id": "test"})
        with pytest.raises(ValueError, match="cancelled"):
            job.check()
    assert handle(lib, "progress", {"id": "test"}) == {}
    assert handle(lib, "list", {})["items"] == []
    study = example_study("campaign").model_dump()
    study["sweep"]["count"] = 1
    study["designs"].pop("Alternative")
    data = handle(lib, "run", dict(study=study, detail="summary"))
    saved = handle(lib, "open", {"id": data["id"]})
    rerun = Study.model_validate(handle(lib, "replay", dict(id=data["id"], variant=0)))
    result = run_study(rerun).cases[0]
    assert result.states
    assert saved == handle(lib, "open", {"id": data["id"]})
    expected = saved["cases"][0]["trials"][0]["metrics"]["coverage_s"]
    assert (
        query_data(result, DataQuery(provider="coverage"))["rows"][0]["covered_seconds"] == expected
    )
