"""Reference and negative cases for the unreleased Studio workflows."""

import gzip
import io
import json
import zipfile
from datetime import UTC, datetime, timedelta
from importlib.resources import files

import numpy as np
import pytest
from astropy import units as u
from astropy.coordinates import ITRS, TEME, CartesianRepresentation
from astropy.time import Time
from astropy.utils import iers
from pydantic import ValidationError

from theatryx import MissionError
from theatryx.cli import main
from theatryx.contracts import NoParameters
from theatryx.studio import apply_stk, preview_stk, read_scenario, run_analysis, scene_paths
from theatryx.studio.coverage import CoverageInputs, TargetWindows, summarize
from theatryx.studio.footprint import View, ViewInputs, footprint
from theatryx.studio.models import TLE, Interval, Scenario
from theatryx.studio.reports import artifact, compare_runs
from theatryx.studio.science import earth_data
from theatryx.studio.server import Library
from theatryx.studio.stk import state_series
from theatryx.studio.stk_files import unpack
from theatryx.studio.trajectories import (
    Trajectory,
    TrajectoryInputs,
    pin_earth,
    provider,
    read_cartesian_csv,
)

FIRST = "1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753"
SECOND = "2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667"


def tag(second):
    return (
        (datetime(2025, 1, 1, tzinfo=UTC) + timedelta(seconds=second))
        .isoformat()
        .replace("+00:00", "Z")
    )


def span(a, b):
    return Interval(start=tag(a), end=tag(b))


def stk(kind, name, content=""):
    return f"stk.v.12.0\nWrittenBy STK_v12.1.0\nBEGIN {kind}\nName {name}\n{content}\nEND {kind}\n".encode()


def study():
    return {
        "Beach.sc": stk(
            "Scenario",
            "Beach",
            "BEGIN Interval\nStart 1 Jan 2025 00:00:00\nStop 1 Jan 2025 01:00:00\nEND Interval\nBEGIN SubObjects\nClass Place\nBeach\nEND Class\nClass Satellite\nScout\nEND Class\nEND SubObjects",
        ),
        "Beach.plc": stk(
            "Place",
            "Beach",
            "BEGIN CentroidPosition\nCentralBody Earth\nDisplayCoords Geodetic\nDisplayAltRef Ellipsoid\nUseTerrainInfo Off\nEcfLatitude 10\nEcfLongitude -20\nEcfAltitude 3\nEND CentroidPosition\nBEGIN AccessConstraints\nElevationAngle Min 7 IncludeIntervals\nEND AccessConstraints\nBEGIN SubObjects\nClass Sensor\nSky\nEND Class\nEND SubObjects",
        ),
        "Sky.sn": stk(
            "Sensor",
            "Sky",
            "BEGIN Pattern\nBEGIN SimpleCone\nConeAngle 12\nEND SimpleCone\nEND Pattern\nBEGIN Pointing\nBEGIN Fixed\nQx 0\nQy 0\nQz 0\nQs 1\nEND Fixed\nEND Pointing",
        ),
        "Scout.sa": stk(
            "Satellite",
            "Scout",
            "BEGIN VehiclePath\nCentralBody Earth\nBEGIN J4Perturbation\nEND J4Perturbation\nEND VehiclePath",
        ),
    }


def archive(members, vdf=False):
    if vdf:
        header = "agi.v_12.0\nWrittenBy STK 12.1.0\nBegin Header\n Begin VDFFiles\n"
        for key in members:
            header += " Begin File\n Name " + key + "\n End File\n"
        return gzip.compress(
            (header + " End VDFFiles\nEnd Header\n").encode()
            + b"".join(str(len(v)).encode() + b"\n" + v for v in members.values())
        )
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for k, v in members.items():
            z.writestr(k, v)
    return data.getvalue()


def test_import_parity_and_partial_merge(tmp_path, capsys):
    source = study()
    expected = preview_stk(source)
    assert (
        expected
        == preview_stk({"study.vdf": archive(source, True)})
        == preview_stk({"study.zip": archive(source)})
    )
    doc = apply_stk(expected)
    assert doc.scenario_version == "2" and doc.interval == span(0, 3600)
    key, point = next(iter(doc.facilities.items()))
    assert (
        point.role == "Place"
        and point.location.longitude_deg == -20
        and point.minimum_elevation_deg == 7
    )
    sensor = next(iter(doc.sensors.values()))
    assert (
        sensor.platform == key and sensor.mount.tilt_deg == 0 and sensor.mount.half_angle_deg == 12
    )
    assert not doc.satellites and any(
        "trajectory" in note for obj in doc.sources.values() for note in obj.notes
    )
    assert apply_stk(expected, base=doc) == doc
    changed = preview_stk(source | {"Beach.plc": source["Beach.plc"].replace(b"Min 7", b"Min 8")})
    with pytest.raises(MissionError, match="Conflicting"):
        apply_stk(changed, base=doc)
    merged = apply_stk(changed, base=doc, namespace="B")
    assert len(merged.facilities) == 2 and len({s.platform for s in merged.sensors.values()}) == 2
    inp = tmp_path / "in.vdf"
    inp.write_bytes(archive(source, True))
    out = tmp_path / "native.yaml"
    assert main(["scenario", "import-stk", str(inp), "--output", str(out)]) == 0
    assert json.loads(capsys.readouterr().out)["objects"] == 4
    assert read_scenario(out.read_bytes()) == doc
    assert main(["scenario", "import-stk", str(inp), "--output", str(out)]) == 1
    assert read_scenario(out.read_bytes()) == doc


def test_stk_bounds_datum_unresolved():
    with pytest.raises(MissionError):
        unpack({"study.zip": archive({"../outside.f": b""})})
    with pytest.raises(MissionError):
        unpack({"study.vdf": gzip.compress(b"Viewer only\nEnd Header\n")})
    inputs = study()
    inputs["Beach.plc"] = inputs["Beach.plc"].replace(b"Ellipsoid", b"MSL")
    doc = apply_stk(preview_stk(inputs))
    assert not doc.facilities and not doc.sensors
    with pytest.raises(MissionError, match="UTC start"):
        apply_stk(preview_stk({"site.f": stk("Facility", "Test")}))
    legacy = read_scenario(files("theatryx.studio").joinpath("example.scenario.yaml").read_bytes())
    d = apply_stk(preview_stk(inputs), base=legacy).model_dump()
    bad = next(key for key, obj in doc.sources.items() if obj.kind == "Satellite")
    d["analyses"]["pending"] = {**d["analyses"]["opportunities"], "targets": [bad]}
    scenario = Scenario.model_validate(d)
    assert run_analysis(scenario, "opportunities")["result"]["status"] == "success"
    with pytest.raises(MissionError, match="Scout"):
        run_analysis(scenario, "pending")


def test_ranges_gaps_no_data_and_comparison():
    result = summarize(
        CoverageInputs(
            interval=span(0, 100),
            windows=TargetWindows(
                targets={
                    "one": [span(-3, 10), span(5, 20), span(20, 30), span(80, 95)],
                    "empty": [],
                    "absent": None,
                }
            ),
        ),
        NoParameters(),
    )
    assert result.targets["one"].covered_seconds == 45
    assert result.targets["one"].gaps == [span(30, 80), span(95, 100)]
    assert result.targets["empty"].longest_gap_seconds == 100 and result.targets["absent"] is None
    from theatryx.studio.reports import ComparisonInputs, difference

    other = summarize(
        CoverageInputs(
            interval=span(0, 100), windows=TargetWindows(targets={"one": [span(20, 90)]})
        ),
        NoParameters(),
    )
    delta = difference(
        ComparisonInputs(baseline=result, candidate=other, interval=span(10, 100)), NoParameters()
    ).targets["one"]
    assert (delta.gained_seconds, delta.lost_seconds, delta.net_seconds) == (50, 15, 35)


def test_vallado_teme_reference_and_itrs():
    from theatryx.studio.trajectories import orbit_evidence

    # Vallado 2006 verification case 00005, published epoch state in TEME km.
    tle = TLE(frame="TEME", line1=FIRST, line2=SECOND)
    epoch = "2000-06-27T18:50:19.733568Z"
    inputs = TrajectoryInputs(
        orbit=Trajectory(elements=tle, orientation=None),
        interval=Interval(start=epoch, end="2000-06-27T18:50:21Z"),
    )
    dates = Interval(start="2000-06-26T18:50:19.733568Z", end="2000-06-28T18:50:19.733568Z")
    details = orbit_evidence(tle, dates)
    assert details["start_offset_days"] == pytest.approx(-1, abs=1e-9)
    assert details["end_offset_days"] == pytest.approx(1, abs=1e-9)
    state, _, _ = provider(inputs)
    position = state.state(np.array([0.0]))[0][0]
    time = Time(epoch, scale="utc")
    with iers.earth_orientation_table.set(earth_data()[0]):
        reference = TEME(
            CartesianRepresentation([7022.46529266, -1400.08296755, 0.03995155] * u.km),
            obstime=time,
        ).transform_to(ITRS(obstime=time))
    assert np.linalg.norm(position - reference.cartesian.xyz.to_value(u.m)) < 0.02
    with pytest.raises(ValidationError, match="checksum"):
        TLE(frame="TEME", line1=FIRST[:-1] + "0", line2=SECOND)


def test_linear_series_and_predicted_orientation():
    csv = (
        "time_utc,x_m,y_m,z_m,vx_m_s,vy_m_s,vz_m_s\n"
        + tag(0)
        + ",7000000,0,0,0,7100,0\n"
        + tag(20)
        + ",7000000,142000,0,0,7100,0\n"
    )
    track = read_cartesian_csv(csv)
    data = "BEGIN Ephemeris\nCentralBody Earth\nCoordinateSystem ICRF\nScenarioEpoch 1 Jan 2025 00:00:00\nInterpolationMethod Lagrange\nInterpolationSamplesM1 1\nDistanceUnit Kilometers\nEphemerisTimePosVel\n0 7000 0 0 0 7.1 0\n20 7000 142 0 0 7.1 0\nEND Ephemeris"
    assert state_series(data) == track
    obs = TrajectoryInputs(orbit=Trajectory(elements=track, orientation=None), interval=span(0, 20))
    state, _, _ = provider(obs)
    pos = state.state(np.array([10.0]))[0]
    assert abs(np.linalg.norm(pos) - np.hypot(7000000, 71000)) < 1e-5
    with pytest.raises(ValueError, match="beyond"):
        provider(obs.model_copy(update={"interval": span(0, 21)}))
    with pytest.raises(ValueError, match="order"):
        state_series(data.replace("SamplesM1 1", "SamplesM1 5"))
    interval = Interval(start="2026-12-20T00:00:00Z", end="2026-12-20T00:05:00Z")
    orientation = pin_earth(interval)
    assert any(row.status == "predicted" for row in orientation.days)
    s = read_scenario(files("theatryx.studio").joinpath("example.scenario.yaml").read_bytes())
    d = s.model_dump()
    d.update(
        interval=interval.model_dump(),
        earth_orientation=orientation.model_dump(),
        scenario_version="2",
    )
    assert scene_paths(Scenario.model_validate(d))


def test_sphere_limb_and_empty_footprint():
    from theatryx.packages import A_M, FLATTENING

    view = View(
        origin_m=[2 * A_M, 0, 0],
        boresight=[-1, 0, 0],
        horizontal=[0, 1, 0],
        vertical=[0, 0, 1],
        shape="cone",
        horizontal_deg=80,
        vertical_deg=80,
    )
    curves = footprint(ViewInputs(view=view), NoParameters()).segments
    pts = np.asarray(curves[0])
    assert len(curves) == 1 and np.allclose(pts[:, 0], A_M / 2)
    assert np.max(abs(np.sum((pts / [A_M, A_M, A_M * (1 - FLATTENING)]) ** 2, axis=1) - 1)) < 1e-12
    assert not footprint(
        ViewInputs(view=view.model_copy(update={"boresight": [1, 0, 0]})), NoParameters()
    ).segments


def test_saved_runs_exports_and_draft_race(tmp_path):
    s = read_scenario(files("theatryx.studio").joinpath("example.scenario.yaml").read_bytes())
    report = run_analysis(s, "opportunities")
    lib = Library(tmp_path)
    a = lib.record("Baseline", report)
    b = lib.record("Copy", report)
    assert a != b and lib.run(a) == report and len(lib.runs()) == 2
    comp = compare_runs(lib.run(a), lib.run(b))
    assert all(
        t["net_seconds"] == 0
        for t in comp["result"]["steps"]["compare"]["output"]["targets"].values()
    )
    with zipfile.ZipFile(io.BytesIO(artifact(report, "zip")[1])) as z:
        assert (
            read_scenario(z.read("scenario.yaml")) == s and json.loads(z.read("run.json")) == report
        )
        assert z.read("observations.csv").startswith(b"sensor_id,target_id,entry_utc")
    lib.draft(a, 1, s)
    lib.draft(a, 3, None)
    lib.draft(a, 2, s)
    assert not lib.drafts()


def test_fixed_rectangle_roll_changes_membership():
    from theatryx.packages import A_M, Station
    from theatryx.studio.models import Mount, Rectangle
    from theatryx.studio.science import ObservationSettings, evaluate_pair

    angle = np.radians(15)

    class ConstantPosition:
        def state(self, t):
            pos = np.tile([A_M + 600000 * np.cos(angle), 600000 * np.sin(angle), 0], (len(t), 1))
            return pos, np.zeros_like(pos), np.zeros_like(pos)

    station = Station(frame="EPSG:4979", latitude_deg=0, longitude_deg=0, ellipsoid_height_m=0)
    settings = ObservationSettings(
        ground_sensor=True,
        minimum_elevation_deg=0,
        sample_step_s=10,
        search_step_s=10,
        tolerance_s=0.1,
    )
    for roll, expected in [(0, True), (90, False)]:
        mount = Mount(
            mode="fixed",
            half_angle_deg=20,
            tilt_deg=0,
            bearing_deg=0,
            steering_limit_deg=0,
            rectangle=Rectangle(vertical_half_angle_deg=5, roll_deg=roll),
        )
        samples, windows = evaluate_pair(ConstantPosition(), span(0, 20), station, mount, settings)
        assert samples[0].observable is expected and bool(windows) is expected
        assert samples[0].sensor_margin_deg == pytest.approx(5 if expected else -10)


def test_icrf_two_body_conversion_and_rejected_frame():
    block = "BEGIN VehiclePath\nCentralBody Earth\nBEGIN TwoBody\nEphemEpoch 1 Jan 2025 00:00:00\nRadiusOfPerigee 7000000\nEccentricity 0.1\nInclination 60\nRightAscension -10\nArgOfPerigee 20\nTrueAnomaly 180\nOrbElemCoordSys ICRF\nPropagationCoordSys ICRF\nEND TwoBody\nEND VehiclePath"

    def orbit(text):
        return next(
            iter(preview_stk({"Survey.sa": stk("Satellite", "Survey", text)}).objects.values())
        ).satellite

    native = orbit(block).orbit
    assert native.semimajor_axis_km == pytest.approx(
        7000 / 0.9
    ) and native.mean_anomaly_deg == pytest.approx(180)
    assert native.ascending_node_deg == 350
    assert orbit(block.replace("ICRF", "J2000")) is None


def test_saved_state_opt_in_and_archive_root():
    data = (
        b"stk.v.12.0\nBEGIN Ephemeris\nCentralBody Earth\nCoordinateSystem ICRF\n"
        b"ScenarioEpoch 1 Jan 2025 00:00:00\nInterpolationMethod Hermite\nInterpolationSamplesM1 5\n"
        b"EphemerisTimePosVel\n0 7000000 0 0 0 7000 0\n1 7000000 7000 0 0 7000 0\nEND Ephemeris"
    )
    sources = {"Survey.e": data}
    assert not next(iter(preview_stk(sources).objects.values())).satellite
    preview = preview_stk(sources, choose_linear=True)
    entry = next(iter(preview.objects.values()))
    assert entry.satellite and entry.source.fields["SourceInterpolation"] == "Hermite / 5"
    assert any("User selected" in note for note in entry.source.notes)
    assert preview == preview_stk(
        {"study.zip": archive({"study/Survey.e": data})}, choose_linear=True
    )


def test_launcher_uses_installed_python_and_preserves_existing_file(tmp_path):
    import sys
    from pathlib import Path

    from theatryx.studio.launcher import write_launcher

    launcher = write_launcher(tmp_path)
    contents = launcher.read_text(encoding="utf-8")
    assert str(Path(sys.executable).absolute()) in contents
    assert "-I -m theatryx.cli studio" in contents
    with pytest.raises(FileExistsError):
        write_launcher(tmp_path)


@pytest.mark.parametrize("platform", ["darwin", "linux", "win32"])
def test_launcher_keeps_virtual_environment_path(tmp_path, monkeypatch, platform):
    import sys
    from pathlib import Path

    from theatryx.studio.launcher import write_launcher

    interpreter = tmp_path / "review environment" / "bin" / "python"
    # Simulate a virtualenv symlink even on Windows without symlink privileges.
    with monkeypatch.context() as patch:
        patch.setattr(sys, "platform", platform)
        patch.setattr(sys, "executable", str(interpreter))
        patch.setattr(Path, "resolve", lambda self: tmp_path / "base-python")
        launcher = write_launcher(tmp_path)
    command = launcher.read_text(encoding="utf-8")
    expected = str(interpreter)
    if platform == "linux":
        # Desktop Entry quoting escapes backslashes twice.
        expected = expected.replace("\\", "\\" * 4)
    assert expected in command
    assert "base-python" not in command
