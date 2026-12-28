import math

import pytest

from theatryx import Mission, MissionError, builtin_registry, run


def evaluate(mission, station, xyz, mask=0):
    data = mission.model_dump()
    data["inputs"]["station"].update(station)
    sample = data["inputs"]["track"]["samples"][0]
    sample.update(zip(("x", "y", "z"), xyz, strict=True))
    data["inputs"]["track"]["samples"] = [sample]
    data["steps"]["elevation"]["parameters"]["minimum_elevation_deg"] = mask
    result = run(Mission.model_validate(data), builtin_registry())
    return result["steps"]["elevation"]["output"]["samples"][0]


@pytest.mark.parametrize(
    ("offset", "mask", "angle", "visible"),
    [
        ((0, 1000, 0), 0, 0, True),
        ((0, -1000, 0), 1, 0, False),
        ((1000, 0, 0), 90, 90, True),
        ((-1000, 0, 0), 0, -90, False),
        ((1000, 0, -1000), 45, 45, True),
        ((-1000, 1000, 0), 0, -45, False),
    ],
)
def test_equatorial_cardinal_geometry(mission, offset, mask, angle, visible):
    dx, y, z = offset
    point = evaluate(mission, {}, (6378137 + dx, y, z), mask)
    assert point["elevation_deg"] == pytest.approx(angle, rel=0, abs=1e-10)
    assert point["visible"] is visible


def test_wgs84_polar_station(mission):
    # Published WGS 84 semi-minor axis rounded to micrometres.
    station = {"latitude_deg": -90, "longitude_deg": -120, "ellipsoid_height_m": 125}
    target = (10000, 0, -(6356752.314245 + 125 + 10000))
    assert evaluate(mission, station, target)["elevation_deg"] == pytest.approx(45, abs=1e-8, rel=0)


def test_published_epsg_topocentric_example(mission):
    # EPSG methods 9836 / 9837 give the target ECEF, origin and independent ENU.
    station = {"latitude_deg": 55, "longitude_deg": 5, "ellipsoid_height_m": 200}
    target = (3771793.968, 140253.342, 5124304.349)
    east, north, up = -189013.869, -128642.040, -4220.171
    expected = math.degrees(math.asin(up / math.hypot(east, north, up)))
    sample = evaluate(mission, station, target)
    assert sample["elevation_deg"] == pytest.approx(expected, rel=0, abs=5e-7)
    assert sample["visible"] is False


def test_coincident_is_undefined(mission):
    with pytest.raises(MissionError, match="coincident") as error:
        evaluate(mission, {}, (6378137, 0, 0))
    assert error.value.location == "elevation"
    assert error.value.code == "execution_failed"


def test_irregular_sample_summary(mission):
    result = run(mission, builtin_registry())
    assert result["steps"]["summary"]["output"] == {
        "fraction_unit": "1",
        "total_samples": 3,
        "visible_samples": 2,
        "visible_sample_fraction": 2 / 3,
    }


def test_summary_rejects_inconsistent_supplied_observations(mission):
    registry = builtin_registry()
    series = run(mission, registry)["steps"]["elevation"]["output"]
    series["samples"][0]["visible"] = True
    raw = mission.model_dump()
    raw["inputs"] = {"series": series}
    del raw["steps"]["elevation"]
    raw["steps"]["summary"]["inputs"] = {"visibility": "inputs.series"}
    with pytest.raises(MissionError, match="inclusive elevation mask"):
        run(Mission.model_validate(raw), registry)
