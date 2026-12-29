"""Sample-supported event brackets for model 2 and preserved historical model 1."""

from importlib.resources import files

import numpy as np
import pytest

from theatryx import MissionError
from theatryx.packages import A_M
from theatryx.studio import Scenario, read_scenario, run_analysis, scene_paths, studio_registry
from theatryx.studio.models import Interval, Mount
from theatryx.studio.reports import artifact, compare_runs
from theatryx.studio.science import ObservationSettings, evaluate_pair


def example():
    return read_scenario(files("theatryx.studio").joinpath("example.scenario.yaml").read_bytes())


def test_observed_short_pass():
    data = example().model_dump()
    data["interval"]["end"] = "2025-01-01T00:10:00Z"
    data["facilities"]["coast"]["minimum_elevation_deg"] = 59.7
    a = data["analyses"]["opportunities"]
    a.update(sensors=["telescope"], targets=["surveyor"])
    a["settings"]["sample_step_s"] = 1
    old = run_analysis(Scenario.model_validate(data), "opportunities")
    assert old["warnings"] and b"Coverage is unreliable" in artifact(old, "html")[1]
    old_output = old["result"]["steps"]["pair_1"]["output"]
    assert old_output["windows"] == []
    assert sum(s["observable"] for s in old_output["samples"]) == 9
    a["settings"]["search_step_s"] = 1
    finer = run_analysis(Scenario.model_validate(data), "opportunities")
    (row,) = compare_runs(old, finer)["resolution_comparison"]
    assert row["windows_changed"] and row["baseline_windows"] == 0 and row["candidate_windows"] == 1
    a["settings"]["search_step_s"] = 20
    data["model_version"] = "2"
    current = Scenario.model_validate(data)
    assert scene_paths(current)
    report = run_analysis(current, "opportunities")
    assert "warnings" not in report
    step = report["result"]["steps"]["pair_1"]
    assert step["version"] == "2"
    assert "two-body" in step["assumptions"][0]
    assert len(report["result"]["environment"]["theatryx_python_sha256"]) == 64
    assert sum(s["observable"] for s in step["output"]["samples"]) == 9
    (window,) = step["output"]["windows"]
    assert window["duration_s"] == 8.5625
    diff = compare_runs(old, report)
    assert diff["warnings"] and diff["changed_settings"]
    assert diff["resolution_comparison"] == []
    assert studio_registry("3").get("studio.engineering_observation").version == "3"
    with pytest.raises(MissionError):
        studio_registry("unknown")


@pytest.mark.parametrize("sign", [1, -1, 0], ids=["pass", "gap", "grazing"])
def test_analytic_short_gap_and_pass(sign):
    # At the equator on the prime meridian, the x displacement is local up.
    # Roots at 4 and 6 s, or an isolated touch at 5 s. East keeps the ray defined.
    class Track:
        def state(self, t):
            xyz = np.zeros((len(t), 3))
            up = sign * (1 - (t - 5) ** 2) if sign else -((t - 5) ** 2)
            xyz[:, 0] = A_M + up
            xyz[:, 1] = 1000
            return xyz, xyz, xyz

    station = (
        example()
        .facilities["coast"]
        .location.model_copy(update={"latitude_deg": 0.0, "longitude_deg": 0.0})
    )
    interval = Interval(start="2025-01-01T00:00:00Z", end="2025-01-01T00:00:10Z")
    mount = Mount(
        mode="fixed", half_angle_deg=90.0, tilt_deg=0.0, bearing_deg=0.0, steering_limit_deg=0.0
    )
    params = ObservationSettings(
        ground_sensor=True,
        minimum_elevation_deg=0.0,
        sample_step_s=1.0,
        search_step_s=10.0,
        tolerance_s=0.001,
    )
    _, windows = evaluate_pair(Track(), interval, station, mount, params, include_samples=True)
    if not sign:
        # A sampled tangent contact has no resolved positive duration.
        assert len(windows) == 1
        assert windows[0].duration_s <= 2 * params.tolerance_s
        return
    assert [w.duration_s for w in windows] == pytest.approx(
        [2.0] if sign == 1 else [4.0, 4.0], abs=0.002
    )
