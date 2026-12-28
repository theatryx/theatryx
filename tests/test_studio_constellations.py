import json
from importlib.resources import files

import pytest
from pydantic import ValidationError

from theatryx import MissionError
from theatryx.cli import main
from theatryx.studio import (
    Scenario,
    WalkerDesign,
    add_constellation,
    load_scenario,
    read_scenario,
    run_analysis,
    scenario_yaml,
)


def example():
    return read_scenario(files("theatryx.studio").joinpath("example.scenario.yaml").read_bytes())


def design(**changes):
    return WalkerDesign.model_validate(
        {
            "pattern": "delta",
            "planes": 5,
            "satellites_per_plane": 7,
            "phasing": 3,
            "altitude_km": 600.0,
            "inclination_deg": 52.0,
            "epoch": "2025-01-01T00:00:00Z",
            "ascending_node_deg": 0.0,
            "argument_of_latitude_deg": 0.0,
            **changes,
        }
    )


def test_published_walker_35_5_3():
    # Ansys Walker Tool 35/5/3 example specifies the positive lead of plane two as 30.85° (truncated).
    base = example()
    fleet = add_constellation(base, "Survey", design())
    members = [s for k, s in fleet.satellites.items() if k not in base.satellites]
    assert len(members) == 35 and len(base.satellites) == 1
    assert members[7].orbit.mean_anomaly_deg == pytest.approx(30.85, abs=0.01)
    assert [s.orbit.ascending_node_deg for s in members[::7]] == [0, 72, 144, 216, 288]
    assert members[1].orbit.mean_anomaly_deg == pytest.approx(51.42857143)
    assert all(s.orbit.semimajor_axis_km == 6978.137 and s.orbit.frame == "GCRS" for s in members)
    assert fleet.sensors == base.sensors


def test_star_wraps_and_single_plane_ring():
    base = example()
    fleet = add_constellation(
        base,
        "Polar",
        design(
            pattern="star",
            planes=2,
            satellites_per_plane=2,
            phasing=1,
            ascending_node_deg=300,
            argument_of_latitude_deg=300,
        ),
    )
    orbits = [sat.orbit for key, sat in fleet.satellites.items() if key not in base.satellites]
    assert [(o.ascending_node_deg, o.mean_anomaly_deg) for o in orbits] == [
        (300, 300),
        (300, 120),
        (30, 30),
        (30, 210),
    ]
    ring = add_constellation(fleet, "Ring", design(planes=1, satellites_per_plane=3, phasing=0))
    assert [
        (s.orbit.ascending_node_deg, s.orbit.mean_anomaly_deg)
        for k, s in ring.satellites.items()
        if k not in fleet.satellites
    ] == [(0, 0), (0, 120), (0, 240)]


@pytest.mark.parametrize(
    "changes",
    [
        {"planes": 0},
        {"planes": 2.5},
        {"phasing": 5},
        {"satellites_per_plane": 0},
        {"phasing": -1},
        {"altitude_km": 0},
        {"planes": 15},
        {"inclination_deg": 181},
    ],
)
def test_invalid_layout(changes):
    with pytest.raises(ValidationError):
        design(**changes)


def test_atomic_edits_and_scenario_limits():
    base = example()
    original = scenario_yaml(base)
    spec = design(planes=2, satellites_per_plane=1, phasing=0)
    fleet = add_constellation(base, "Coast", spec, sensor_half_angle_deg=30)
    assert add_constellation(base, "Coast", spec, sensor_half_angle_deg=30) == fleet
    with pytest.raises(MissionError, match="already uses"):
        add_constellation(fleet, " COAST ", spec)
    with pytest.raises(MissionError, match="exceed 100"):
        add_constellation(base, "Large", design(planes=10, satellites_per_plane=10))
    with pytest.raises(ValidationError):
        add_constellation(base, "Cone", spec, sensor_half_angle_deg=0)
    last_key = list(fleet.satellites)[-1]
    data = base.model_dump()
    data["facilities"][last_key + "_sensor"] = data["facilities"]["coast"]
    collision = Scenario.model_validate(data)
    with pytest.raises(MissionError, match="ID is in use"):
        add_constellation(collision, "Coast", spec, sensor_half_angle_deg=30)
    assert collision.satellites == base.satellites and scenario_yaml(base) == original


def test_cli_sdk_roundtrip_and_observation(tmp_path, capsys):
    base = example()
    data = base.model_dump()
    data["scenario_version"] = "1"
    source = tmp_path / "original.yaml"
    source.write_text(scenario_yaml(Scenario.model_validate(data)), encoding="utf-8")
    output = tmp_path / "constellation.yaml"
    args = [
        "scenario",
        "add-constellation",
        str(source),
        "--output",
        str(output),
        "--name",
        "Coast",
        "--planes",
        "2",
        "--per-plane",
        "2",
        "--phasing",
        "1",
        "--altitude-km",
        "600",
        "--inclination-deg",
        "52",
        "--sensor-half-angle-deg",
        "40",
    ]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["satellites_added"] == 4
    edited = load_scenario(output)
    assert edited == add_constellation(
        base, "Coast", design(planes=2, satellites_per_plane=2, phasing=1), sensor_half_angle_deg=40
    )
    assert main(args) == 1 and load_scenario(output) == edited
    data = edited.model_dump()
    members = set(edited.satellites) - base.satellites.keys()
    sensors = [k for k, s in edited.sensors.items() if s.platform in members]
    assert len(sensors) == 4 and all(edited.sensors[k].mount.half_angle_deg == 40 for k in sensors)
    observation = data["analyses"]["opportunities"]
    observation.update(
        sensors=sensors,
        targets=["coast"],
        interval={"start": base.interval.start, "end": "2025-01-01T00:03:00Z"},
    )
    report = run_analysis(Scenario.model_validate(data), "opportunities")
    assert {(p["sensor"], p["target"]) for p in report["pairs"].values()} == {
        (s, "coast") for s in sensors
    }
