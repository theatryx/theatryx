"""Independent checks for the opt-in design models."""

import pytest

from theatryx.studio import example, run_analysis
from theatryx.studio.models import Scenario


def advanced(**params):
    d = example("mask").model_dump()
    d.update(scenario_version="3", model_version="3", engineering=params)
    d["analyses"]["opportunities"].update(sensors=["camera"], targets=["coast"])
    return d


def pair(d):
    return run_analysis(Scenario.model_validate(d), "opportunities")["result"]["steps"]["pair_1"][
        "output"
    ]


def test_constraints():
    a = pair(advanced())
    assert a["windows"] and a["windows"] == a["geometric_windows"]
    for limit in [{"max_range_km": 1}, {"dwell_s": 10800}, {"tracking_deg_s": 0.00001}]:
        b = pair(advanced(sensors={"camera": limit}))
        assert b["geometric_windows"] and not b["windows"]
    with pytest.raises(ValueError):
        Scenario.model_validate(
            advanced(sensors={"camera": {"min_range_km": 100, "max_range_km": 1}})
        )
    with pytest.raises(ValueError):
        Scenario.model_validate({**advanced(), "scenario_version": "2"})


def test_station_and_radio():
    # Two points on the equator, 1 km apart on the same ellipsoid normal.
    d = advanced(
        sensors={
            "camera": {
                "radio": {
                    "frequency_mhz": 1000,
                    "tx_dbm": 30,
                    "tx_gain_dbi": 0,
                    "rx_gain_dbi": 0,
                    "loss_db": 0,
                    "threshold_dbm": -70,
                    "rate_mbps": 2,
                }
            }
        }
    )
    site = d["facilities"]["coast"]
    site["location"].update(latitude_deg=0, longitude_deg=0)
    d["facilities"]["mast"] = {**site, "location": {**site["location"], "ellipsoid_height_m": 1000}}
    d["sensors"]["camera"].update(platform="coast")
    d["analyses"]["opportunities"]["targets"] = ["mast"]
    d["engineering"]["platforms"] = {
        "mast": {
            "kind": "aircraft",
            "route": [
                dict(time=t, latitude_deg=0, longitude_deg=0, height_m=1000)
                for t in d["interval"].values()
            ],
        }
    }
    out = pair(d)
    assert out["samples"][0]["metrics"]["link_margin_db"] == pytest.approx(7.55, abs=0.02)
    assert out["capacity_mb"] == 2700
    d["engineering"]["platforms"]["coast"] = {
        "available": [{"start": "2025-01-01T00:00:05Z", "end": "2025-01-01T00:00:08Z"}]
    }
    assert pair(d)["windows"][0]["duration_s"] == pytest.approx(3, abs=0.1)


def test_optics():
    d = advanced(
        sensors={
            "camera": {
                "optics": {
                    "focal_mm": 50,
                    "pixel_um": 5,
                    "width_px": 2000,
                    "height_px": 1000,
                    "exposure_ms": 1,
                }
            }
        }
    )
    m = pair(d)["samples"][0]["metrics"]
    assert m["sample_m"] == pytest.approx(0.1 * m["range_km"])
    assert m["width_m"] == pytest.approx(m["sample_m"] * 2000)


def test_motion():
    d = example("aircraft").model_dump()
    assert pair(d)["windows"]
    r = d["engineering"]["platforms"]["aircraft"]["route"]
    r[1]["time"] = r[0]["time"]
    with pytest.raises(ValueError):
        Scenario.model_validate(d)


def test_schedule_and_ensemble():
    from theatryx.studio.planning import plan
    from theatryx.studio.variants import generate

    report = run_analysis(example("competing"), "opportunities")
    result = plan(report)
    assert result["tasks"] and result["rejected"]
    spec = {
        "seed": 73,
        "count": 2,
        "variables": [{"path": "facilities.coast.minimum_elevation_deg", "low": 1, "high": 10}],
    }
    study = example("mask")
    assert generate(study, spec) == generate(study, spec)


def test_profile_constraints_and_comparison():
    from theatryx.studio.reports import compare_runs

    for name in ("horizon", "crosslink", "agile", "contact", "aircraft", "vessel", "vehicle"):
        a, b = [run_analysis(example(name, v), "opportunities") for v in (False, True)]
        assert (
            a["coverage"]["steps"]["coverage"]["output"]
            != b["coverage"]["steps"]["coverage"]["output"]
        )
        diff = compare_runs(a, b)
        assert diff["changed_inputs"] and diff["engineering_changes"]
    from theatryx.studio.routes import generate_route

    p = example("aircraft").engineering.platforms["aircraft"]
    spec = dict(seed=13, limits={"kind": "aircraft"}, start=p.route[0], end=p.route[-1])
    assert len(generate_route(spec).route) == 5
    with pytest.raises(ValueError, match="feasible"):
        generate_route(
            {**spec, "exclusion": [[31, -62.02], [33, -62.02], [33, -61.98], [31, -61.98]]}
        )
    with pytest.raises(ValueError, match="speed"):
        generate_route({**spec, "limits": {"kind": "aircraft", "max_speed_mps": 1}})


def test_delivery_and_resource_cases():
    from theatryx.studio import plan

    for key in ("power", "storage", "delivery"):
        a, b = [plan(run_analysis(example(key, v), "opportunities")) for v in (False, True)]
        if key == "delivery":
            assert a["delivered_mb"] == 60 and not b["deliveries"]["survey"]["complete"]
        else:
            assert a["rejected"] and b["completed"] == 1
    report = run_analysis(example("competing"), "opportunities")
    assert plan(report, "manual")["completed"] == 0
    for goal in ("priority", "deadline", "count", "coverage", "energy", "delivery"):
        assert plan(report, goal)["completed"] == 1


def test_campaign_inputs_and_failures():
    from theatryx.studio.variants import campaign, generate

    s = example("campaign")
    spec = {
        "seed": 9,
        "count": 3,
        "variables": [{"path": "facilities.coast.minimum_elevation_deg", "choices": [5.0, 20.0]}],
    }
    cancelled = iter([False, True])
    with pytest.raises(ValueError, match="Study cancelled"):
        campaign(s, "opportunities", spec, cancel=lambda: next(cancelled))
    result = campaign(s, "opportunities", spec)
    assert len(result["runs"]) == 3 and result["summary"]["coverage_s"]["p50"] > 0
    assert result["runs"][0]["scenario"] == generate(s, spec)[0]["scenario"]
    with pytest.raises(ValueError):
        generate(s, {**spec, "count": 100000})
    with pytest.raises(ValueError):
        generate(s, {**spec, "variables": [{"path": "name", "low": 0, "high": 1}]})


def test_standalone_performance():
    from theatryx.contracts import NoParameters
    from theatryx.studio import studio_registry
    from theatryx.studio.performance import ImagingInputs, LinkInputs, RaySet

    registry = studio_registry("3")
    rays = RaySet(range_m=[1000.0], rate_rad_s=[0.01], off_axis_deg=[0.0])
    camera = example("optical").engineering.sensors["camera"].optics
    values = registry.get("studio.optics").execute(
        ImagingInputs(rays=rays, camera=camera), NoParameters()
    )
    assert values.sample_m == pytest.approx([0.1])
    assert values.width_m == pytest.approx([600])
    assert values.uncompensated_smear_px == pytest.approx([0.01])
    radio = example("contact").engineering.sensors["camera"].radio
    link = registry.get("studio.radio").execute(LinkInputs(rays=rays, radio=radio), NoParameters())
    assert link.received_dbm == pytest.approx([-17.3], abs=0.1)


def test_timed_profiles_and_legacy_copy():
    from theatryx.studio import scenario_yaml

    assert "engineering" not in scenario_yaml(example("mask"))
    d = example("aircraft").model_dump()
    p = d["engineering"]["platforms"]["aircraft"]
    p["attitude"] = [
        dict(time=t, yaw_deg=0, pitch_deg=90, roll_deg=0) for t in d["interval"].values()
    ]
    assert not pair(d)["windows"]
    p["attitude"] = []
    p["route"][0]["longitude_deg"] = 179.9
    p["route"][1]["longitude_deg"] = -179.9
    d["facilities"]["coast"]["location"]["longitude_deg"] = 180.0
    assert pair(d)["windows"]
    p["region"] = {"exclusion": [[31, 179.99], [33, 179.99], [33, -179.99], [31, -179.99]]}
    with pytest.raises(ValueError):
        Scenario.model_validate(d)


def test_deadline_and_interruption():
    from theatryx.studio import plan
    from theatryx.studio.models import PlatformProfile
    from theatryx.studio.planning import transition

    assert transition(30.0, PlatformProfile(slew_deg_s=5, acceleration_deg_s2=5, settle_s=1)) == 8
    r = run_analysis(example("delivery"), "opportunities")
    r["scenario"]["engineering"]["platforms"]["surveyor"]["slew_deg_s"] = None
    r["scenario"]["engineering"]["platforms"]["surveyor"]["settle_s"] = 0
    req = r["scenario"]["engineering"]["requests"]["survey"]
    req["locked_start"] = "2025-01-01T00:00:00Z"
    req["deadline"] = "2025-01-01T00:03:36Z"

    def win(start, end):
        return dict(start="2025-01-01T00:" + start + "Z", end="2025-01-01T00:" + end + "Z")

    for key, pair_id in r["pairs"].items():
        r["result"]["steps"][key]["output"]["windows"] = (
            [win("00:00", "01:00")]
            if pair_id["sensor"] == "camera"
            else [win("01:00", "02:00"), win("03:00", "04:00")]
        )
    assert plan(r, "manual")["deliveries"]["survey"]["complete"]
    req["deadline"] = "2025-01-01T00:03:35Z"
    assert plan(r)["deliveries"]["survey"]["remaining_mb"] == pytest.approx(0.625)
    req["interruption"] = "continuous"
    assert plan(r)["delivered_mb"] == 0


def test_scene_and_profiles():
    import numpy as np

    from theatryx.studio import scene_paths

    d = example("aircraft")
    path = scene_paths(d)["aircraft"]
    assert path["time_offsets_s"][0] == 0
    assert path["time_offsets_s"][-1] == 600
    assert np.linalg.norm(np.array(path["positions"][-1]) - path["positions"][0]) > 37000
    assert np.allclose(np.linalg.norm(path["vertical"], axis=1), 1)
    data = d.model_dump()
    data["engineering"]["sensors"]["camera"]["optics"]["min_sun_deg"] = 90.0
    o = pair(data)
    assert o["geometric_windows"] and not o["windows"]
    assert "sun_deg" in o["samples"][0]["metrics"]


def test_duty_cycle_and_invalid_campaign():
    from theatryx.studio import campaign, plan

    d = example("competing").model_dump()
    d["engineering"]["sensors"]["camera"]["duty_percent"] = 0.1
    assert plan(run_analysis(Scenario.model_validate(d), "opportunities"))["completed"] == 0
    spec = {
        "seed": 3,
        "count": 3,
        "variables": [{"path": "facilities.coast.minimum_elevation_deg", "choices": [120.0]}],
    }
    assert campaign(example("campaign"), "opportunities", spec)["failures"] == 3
    spec["count"] = 100
    spec["variables"][0]["choices"] = [5.0]
    # Each trial fits. The aggregate exceeds the 6 million evaluation budget.
    fleet = example("revisit", True).model_dump()
    fleet["analyses"]["opportunities"]["settings"]["search_step_s"] = 3.0
    trial = Scenario.model_validate(fleet)
    assert campaign(trial, "opportunities", spec, preview=True)["estimated"] > 6_000_000
    with pytest.raises(ValueError, match="estimated"):
        campaign(trial, "opportunities", spec)
