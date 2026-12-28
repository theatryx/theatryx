import json
import math
from datetime import datetime
from importlib.resources import files
from pathlib import Path

import numpy as np
import pytest

from theatryx import MissionError
from theatryx.studio import Scenario, read_scenario, run_analysis
from theatryx.studio.models import Interval, Mount
from theatryx.studio.science import (
    GM,
    Ephemeris,
    ObservationSettings,
    PairInputs,
    observation,
)

REFERENCE = json.loads(
    (Path(__file__).parent / "fixtures/studio-orekit.json").read_text(encoding="utf-8-sig")
)


@pytest.fixture
def example():
    return read_scenario(files("theatryx.studio").joinpath("example.scenario.yaml").read_bytes())


@pytest.mark.parametrize(
    "case", REFERENCE, ids=["ground-tracking", "space-tracking", "space-fixed", "ground-fixed"]
)
@pytest.mark.parametrize("include_samples", [False, True], ids=["model-1", "model-2"])
def test_orekit_reference(example, case, include_samples):
    orbit = example.satellites["surveyor"].orbit.model_copy(
        update={"eccentricity": case["eccentricity"]}
    )
    eph = Ephemeris(orbit, example.interval)
    coordinates = eph.state(np.array([0.0, 600.0, 3600.0]))[0]
    assert np.max(np.linalg.norm(coordinates - case["positions_m"], axis=1)) < 0.1
    mount = Mount(
        mode=case["mode"],
        half_angle_deg=case["half"],
        tilt_deg=case["tilt"],
        bearing_deg=case["bearing"],
        steering_limit_deg=case["steering"],
    )
    inputs = PairInputs(
        orbit=orbit,
        interval=example.interval,
        station=example.facilities["coast"].location,
        mount=mount,
    )
    settings = ObservationSettings(
        sample_step_s=137,
        search_step_s=20,
        tolerance_s=0.1,
        ground_sensor=case["ground"],
        minimum_elevation_deg=5,
    )
    out = observation(inputs, settings, include_samples=include_samples)
    start = datetime.fromisoformat(example.interval.start)
    windows = [
        [(datetime.fromisoformat(t) - start).total_seconds() for t in (w.start, w.end)]
        for w in out.windows
    ]
    np.testing.assert_allclose(windows, case["windows_s"], rtol=0, atol=0.1)
    assert out.windows[0].clipped_start == (windows[0][0] == 0)
    assert all(not w.clipped_end for w in out.windows)


def test_analytic_apsides(example):
    orbit = example.satellites["surveyor"].orbit.model_copy(
        update={"eccentricity": 0.12, "mean_anomaly_deg": 0}
    )
    a = orbit.semimajor_axis_km * 1000
    half_period = math.pi * math.sqrt(a**3 / GM)
    p, along, normal = Ephemeris(orbit, example.interval).state(np.array([0.0, half_period]))
    np.testing.assert_allclose(np.linalg.norm(p, axis=1), [a * 0.88, a * 1.12], rtol=0, atol=1e-6)
    np.testing.assert_allclose(np.sum(along * normal, axis=1), 0, atol=1e-12)


def test_short_window_between_display_samples(example):
    case = REFERENCE[-1]
    orbit = example.satellites["surveyor"].orbit.model_copy(
        update={"eccentricity": case["eccentricity"]}
    )
    inputs = PairInputs(
        orbit=orbit,
        interval=example.interval,
        station=example.facilities["coast"].location,
        mount=Mount(
            mode="fixed",
            half_angle_deg=case["half"],
            tilt_deg=case["tilt"],
            bearing_deg=case["bearing"],
            steering_limit_deg=0,
        ),
    )
    out = observation(
        inputs,
        ObservationSettings(
            sample_step_s=10800,
            search_step_s=5,
            tolerance_s=0.02,
            ground_sensor=True,
            minimum_elevation_deg=5,
        ),
    )
    assert len(out.samples) == 2 and not any(s.observable for s in out.samples)
    assert len(out.windows) == 1 and 260 < out.windows[0].duration_s < 263


def test_below_horizon_and_clipped_window(example):
    d = example.model_dump()
    d["interval"]["end"] = "2025-01-01T00:01:00Z"
    first = run_analysis(Scenario.model_validate(d), "opportunities")["result"]["steps"]
    for step in first.values():
        (w,) = step["output"]["windows"]
        assert w["duration_s"] == 60 and w["clipped_start"] and w["clipped_end"]
    site = d["facilities"]["coast"]["location"]
    site.update(latitude_deg=-site["latitude_deg"], longitude_deg=site["longitude_deg"] + 180)
    for step in run_analysis(Scenario.model_validate(d), "opportunities")["result"][
        "steps"
    ].values():
        assert step["output"]["windows"] == []
        assert all(
            s["elevation_deg"] < 0 and not s["observable"] for s in step["output"]["samples"]
        )


@pytest.mark.parametrize(
    ("start", "end", "message"),
    [
        ("2050-01-01T00:00:00Z", "2050-01-02T00:00:00Z", "Earth-orientation"),
        ("2016-12-31T23:59:59Z", "2017-01-01T00:00:01Z", "leap second"),
    ],
)
def test_unsupported_times(example, start, end, message):
    interval = Interval(start=start, end=end)
    with pytest.raises(ValueError, match=message):
        Ephemeris(example.satellites["surveyor"].orbit, interval)


def test_invalid_interval_and_volume(example):
    d = example.model_dump()
    a = d["analyses"]["opportunities"]
    a["interval"] = {**d["interval"], "start": "2024-12-31T12:00:00Z"}
    with pytest.raises(MissionError, match="inside the scenario"):
        run_analysis(Scenario.model_validate(d), "opportunities")
    a["interval"] = None
    a["settings"]["sample_step_s"] = 1e-10
    with pytest.raises(MissionError, match="Shorten"):
        run_analysis(Scenario.model_validate(d), "opportunities")
