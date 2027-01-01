"""Additional licensed STK comparisons, using local data and synthetic stations."""

import json
import tempfile
from pathlib import Path

import numpy as np

from theatryx.studio import example
from theatryx.studio.models import TLE, Interval, Station
from theatryx.studio.science import earth_data, site_axes
from theatryx.studio.stk_reference import desktop, samples, satellite, setup, utcg
from theatryx.studio.trajectories import TabulatedOrTLE
from theatryx.studio.verification import compare

# Vallado verification case 00005, retained by tests/test_studio_import_release.py.
TLE1 = "1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753"
TLE2 = "2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667"


def sgp4(r, tmp):
    span = Interval(start="2000-06-27T18:50:19.733568Z", end="2000-06-28T18:50:19.733568Z")
    setup(r, span)
    tle = TLE(frame="TEME", line1=TLE1, line2=TLE2)
    path = tmp / "reference.tle"
    path.write_text(TLE1 + "\n" + TLE2 + "\n", encoding="ascii")
    r.ExecuteCommand("New / */Satellite Vallado")
    r.ExecuteCommand(
        f'SetState */Satellite/Vallado SGP4 UseScenarioInterval 60 00005 TLESource Automatic Source File "{path}" UseTLE All SwitchMethod Midpoint'
    )
    r.UnitPreferences.SetCurrentUnit("DateFormat", "EpSec")
    obs = samples(
        r.GetObjectFromPath("*/Satellite/Vallado"), "Cartesian Position/Fixed", span.seconds, 60.0
    )
    core = TabulatedOrTLE(tle, span, earth_data()[0]).state(obs[:, 0])[0]
    return [
        compare(
            "Vallado fixed m",
            np.linalg.norm(core - obs[:, 1:], axis=1),
            np.zeros(len(obs)),
            10.0,
            obs[:, 0],
        )
    ]


def common(r, tmp):
    s = example("delivery")
    setup(r, s.interval)
    sat = satellite(r, s.interval, s.satellites["surveyor"].orbit)
    r.ExecuteCommand("New / */Facility Ground")
    f = r.GetObjectFromPath("*/Facility/Ground")
    f.UseTerrain = False
    f.Position.AssignGeodetic(32, -62, 0)
    r.UnitPreferences.SetCurrentUnit("DateFormat", "EpSec")
    access = f.GetAccessToObject(sat)
    access.ComputeAccess()
    ds = (
        access.DataProviders.GetDataPrvTimeVarFromPath("AER Data/Default").Exec(0, 240, 10).DataSets
    )
    time, az, el, rng = [
        np.array(ds.GetDataSetByName(k).GetValues(), dtype=float)
        for k in ("Time", "Azimuth", "Elevation", "Range")
    ]
    states = samples(sat, "Cartesian Position/Fixed", 240, 10)
    assert np.allclose(time, states[:, 0])
    p, z, n, e = site_axes(s.facilities["coast"].location)
    ray = states[:, 1:] - p
    distance = np.linalg.norm(ray, axis=1)
    elevation = np.degrees(np.arcsin(ray @ z / distance))
    azimuth = np.degrees(np.arctan2(ray @ e, ray @ n)) % 360
    return [
        compare("Common range m", distance, rng, 1, time),
        compare("Elevation deg", elevation, el, 0.001, time),
        compare("Azimuth deg", (azimuth - az + 180) % 360 - 180, np.zeros(len(time)), 0.001, time),
    ]


def routes(r, tmp):
    span = Interval(start="2025-01-01T00:00:00Z", end="2025-01-01T00:10:00Z")
    setup(r, span)
    rows = []
    for k, kind, height in (
        ("aircraft", "Aircraft", 2000),
        ("vessel", "Ship", 0),
        ("vehicle", "GroundVehicle", 10),
    ):
        r.UnitPreferences.SetCurrentUnit("DateFormat", "UTCG")
        print("Testing", kind, flush=True)
        path = tmp / (k + ".e")
        lines = [
            "stk.v.12.0",
            "BEGIN Ephemeris",
            "NumberOfEphemerisPoints 61",
            "ScenarioEpoch " + utcg(span.start),
            "InterpolationMethod Lagrange",
            "InterpolationOrder 1",
            "CentralBody Earth",
            "CoordinateSystem Fixed",
            "DistanceUnit Meters",
            "EphemerisLLATimePos",
        ]
        expected = []
        for t in range(0, 601, 10):
            lon = -62.2 + 0.4 * t / 600
            lines.append(f"{t} 32 {lon} {height}")
            expected.append(
                site_axes(
                    Station(
                        frame="EPSG:4979",
                        latitude_deg=32.0,
                        longitude_deg=lon,
                        ellipsoid_height_m=float(height),
                    )
                )[0]
            )
        path.write_text("\n".join(lines + ["END Ephemeris", ""]), encoding="ascii")
        r.ExecuteCommand(f"New / */{kind} Route")
        r.ExecuteCommand(f'SetState */{kind}/Route FromFile "{path}"')
        r.UnitPreferences.SetCurrentUnit("DateFormat", "EpSec")
        obs = samples(r.GetObjectFromPath(f"*/{kind}/Route"), "Cartesian Position/Fixed", 600, 10)
        rows.append(
            compare(
                k + " positions m",
                np.linalg.norm(np.array(expected) - obs[:, 1:], axis=1),
                np.zeros(len(obs)),
                1.0,
                obs[:, 0],
            )
        )
    return rows


def main():
    rows = []
    failures = []
    with tempfile.TemporaryDirectory() as folder, desktop() as root:
        for fn in (routes, common, sgp4):
            try:
                for row in fn(root, Path(folder)):
                    print(row["quantity"], row["maximum"], row["pass"], flush=True)
                    rows.append(row)
            except Exception as exc:
                print(fn.__name__, exc, flush=True)
                import traceback

                traceback.print_exc()
                failures.append(fn.__name__)
    Path("build/rc005/geometry.json").write_text(json.dumps(rows), encoding="utf8")
    assert not failures and all(row["pass"] for row in rows), failures


if __name__ == "__main__":
    main()
