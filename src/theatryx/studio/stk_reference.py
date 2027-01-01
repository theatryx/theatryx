"""Explicit local STK Desktop comparisons. No attachment to a user's scenario."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from importlib import import_module
from typing import Any

import numpy as np

from .models import Interval, Orbit


@contextmanager
def desktop() -> Iterator[Any]:
    try:
        api = import_module("agi.stk12.stkdesktop")
    except ImportError as exc:
        raise ValueError(
            "Install the STK 12 Python API from your licensed local installation"
        ) from exc
    app = api.STKDesktop.StartApplication(visible=False, userControl=False)
    try:
        yield app.Root
    finally:
        app.ShutDown()


def utcg(tag: str) -> str:
    t = datetime.fromisoformat(tag)
    month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[t.month - 1]
    return f"{t.day} {month} {t.year} {t:%H:%M:%S.%f}"


def write_eop(path: Any, span: Interval) -> None:
    """Mirror the locally installed IERS B rotation inputs in CSSI EOP 1.1 format."""
    import erfa
    from astropy.time import Time

    from .science import earth_data

    table, _ = earth_data()
    lo = int(Time(span.start).mjd)
    hi = int(Time(span.end).mjd) + 1
    days = table["MJD"].value
    if lo < days[0] or hi > days[-1]:
        raise ValueError("IERS B coverage is insufficient")
    rows = []
    for row in table[(days >= lo - 40) & (days <= hi + 40)]:
        mjd = int(row["MJD"].value)
        y, m, d, _ = erfa.jd2cal(2400000.5, mjd)
        dat = int(erfa.dat(y, m, d, 0.0))
        x, pole, ut1, lod = (float(row[k].value) for k in ("PM_x", "PM_y", "UT1_UTC", "LOD"))
        rows.append(
            f"{y:04d} {m:02d} {d:02d}{mjd:6d}{x:10.6f}{pole:10.6f}{ut1:11.7f}{lod:11.7f}"
            + 4 * f"{0:10.6f}"
            + f"{dat:4d}"
        )
    path.write_text(
        "VERSION 1.1\nUPDATED "
        + Time(hi, format="mjd").datetime.strftime("%Y %b %d %H:%M:%S +00:00")
        + "\nFRAME ITRF2020\nNUM_OBSERVED_POINTS "
        + str(len(rows))
        + "\nBEGIN OBSERVED\n"
        + "\n".join(rows)
        + "\nEND OBSERVED\nNUM_PREDICTED_POINTS 0\nBEGIN PREDICTED\nEND PREDICTED\n",
        encoding="ascii",
    )


def setup(root: Any, span: Interval) -> Any:
    if root.CurrentScenario is not None:
        root.CloseScenario()
    root.UnitPreferences.SetCurrentUnit("DateFormat", "UTCG")
    root.NewScenario("EngineeringComparison")
    sc = root.CurrentScenario
    sc.SetTimePeriod(utcg(span.start), utcg(span.end))
    sc.Epoch = utcg(span.start)
    from pathlib import Path
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as directory:
        eop = Path(directory) / "EOP-v1.1.txt"
        write_eop(eop, span)
        root.ExecuteCommand(f'EarthData * EOPFile "{eop}"')
    root.UnitPreferences.SetCurrentUnit("Distance", "m")
    root.UnitPreferences.SetCurrentUnit("Time", "sec")
    root.UnitPreferences.SetCurrentUnit("Angle", "deg")
    root.ExecuteCommand("Units_Set * Connect Distance Meter")
    root.ExecuteCommand("AccessConfig / UseLightTimeDelay Off")
    root.ExecuteCommand("AccessConfig / TimeConvergence 0.001")
    return sc


def satellite(root: Any, span: Interval, o: Orbit, index: int = 0) -> Any:
    path = f"*/Satellite/S{index}"
    root.ExecuteCommand(f"New / */Satellite S{index}")
    method = "J2Perturbation" if getattr(o, "propagator", None) == "j2" else "TwoBody"
    root.ExecuteCommand(
        f'SetState {path} Classical {method} "{utcg(span.start)}" "{utcg(span.end)}" 10 ICRF "{utcg(o.epoch)}" {o.semimajor_axis_km * 1000} {o.eccentricity} {o.inclination_deg} {o.argument_of_periapsis_deg} {o.ascending_node_deg} {o.mean_anomaly_deg}'
    )
    return root.GetObjectFromPath(path)


def samples(obj: Any, name: str, end: float, step: float) -> Any:
    dp = obj.DataProviders.GetDataPrvTimeVarFromPath(name)
    data = dp.Exec(0, end, step)
    return np.column_stack(
        [data.DataSets.GetDataSetByName(k).GetValues() for k in ("Time", "x", "y", "z")]
    ).astype(float)


def intervals(obj: Any, name: str, end: float) -> list[list[float]]:
    data = obj.DataProviders.GetDataPrvIntervalFromPath(name).Exec(0, end)
    if not data.DataSets.Count:
        return []
    edges: list[list[float]] = (
        np.column_stack(
            [data.DataSets.GetDataSetByName(k).GetValues() for k in ("Start Time", "Stop Time")]
        )
        .astype(float)
        .tolist()
    )
    return edges


def reference(result: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """Match unique design orbits, umbra and supported spacecraft-to-site geometry."""
    from .engineering import Endpoint, Motion
    from .fidelity import light_profile, norm
    from .models import PlatformProfile
    from .routes import time_delta
    from .science import Ephemeris, site_axes
    from .verification import compare

    rows: list[dict[str, Any]] = []
    gaps = ["Geometry comparisons exclude scheduling, throughput, power and processing."]
    seen: set[tuple[str, str]] = set()

    def events(label: str, left: list[list[float]], right: list[list[float]], tol: float) -> None:
        if len(left) != len(right) or not left:
            rows.append(
                {
                    "quantity": label,
                    "count": len(left),
                    "reference_count": len(right),
                    "pass": len(left) == len(right),
                    "residuals": [],
                    "tolerance": tol,
                }
            )
        else:
            times = np.ravel(right)
            rows.append(compare(label, np.ravel(left), times, tol, times))

    with desktop() as root:
        gaps.append(
            root.ExecuteCommand("GetSTKVersion /").Item(0)
            + " / ICRF and Fixed / IERS B / geometric access / no light time"
        )
        for case in result.cases:
            s = result.study.designs[case.name]
            analysis = s.analyses[result.study.analysis]
            span = analysis.interval or s.interval
            if s.earth_orientation:
                gaps.append(case.name + " custom orientation excluded")
                continue
            for pid, platform in s.satellites.items():
                orbit = platform.orbit
                if not isinstance(orbit, Orbit):
                    gaps.append(
                        case.name + " / " + pid + " requires an external ephemeris or SGP4 adapter"
                    )
                    continue
                if len(seen) >= 4 and (orbit.model_dump_json(), span.model_dump_json()) not in seen:
                    gaps.append(case.name + " / representative first four spacecraft only")
                    break
                label = case.name + " / " + pid + " / "
                identity = (orbit.model_dump_json(), span.model_dump_json())
                if identity not in seen:
                    seen.add(identity)
                    setup(root, span)
                    sat = satellite(root, span, orbit)
                    root.UnitPreferences.SetCurrentUnit("DateFormat", "EpSec")
                    step = max(60.0, span.seconds / 1440.0)
                    ref = samples(sat, "Cartesian Position/ICRF", span.seconds, step)
                    fixed = samples(sat, "Cartesian Position/Fixed", span.seconds, step)
                    t = ref[:, 0]
                    ephem = Ephemeris(orbit, span)
                    x, v, _ = ephem.inertial(t)
                    pos = ephem.state(t)[0]
                    zeros = np.zeros(len(t))
                    tol = 100 if orbit.propagator else 1
                    for key, actual, expected in [("ICRF m", x, ref), ("Fixed m", pos, fixed)]:
                        rows.append(
                            compare(label + key, norm(actual - expected[:, 1:]), zeros, tol, t)
                        )
                    if not orbit.propagator:
                        velocity = samples(sat, "Cartesian Velocity/ICRF", span.seconds, step)
                        rows.append(
                            compare(
                                label + "velocity m/s", norm(v - velocity[:, 1:]), zeros, 0.001, t
                            )
                        )
                    motion = Motion(
                        Endpoint(body=platform, profile=PlatformProfile(), orientation=None), span
                    )
                    segments = light_profile(motion, span)
                    for name, limit in (("Umbra", 0), ("Sunlight", 1)):
                        core = [[a, b] for a, b, f in segments if abs(f - limit) < 1e-8]
                        events(
                            label + name + " s",
                            core,
                            intervals(sat, "Lighting Times/" + name, span.seconds),
                            1.0,
                        )
                else:
                    setup(root, span)
                    sat = satellite(root, span, orbit)
                    root.UnitPreferences.SetCurrentUnit("DateFormat", "EpSec")
                for j, (pair, info) in enumerate(case.report["pairs"].items()):
                    sid, target = info["sensor"], info["target"]
                    sensor = s.sensors[sid]
                    if sensor.platform != pid or target not in s.facilities:
                        continue
                    if j >= 20:
                        gaps.append(label + "sensor sample limited to first 20 pairs")
                        break
                    m = sensor.mount
                    e = s.engineering
                    profile = e.platforms.get(pid) if e else None
                    ground = e.platforms.get(target) if e else None
                    angle = m.steering_limit_deg if m.mode == "tracking" else m.half_angle_deg
                    if (
                        m.tilt_deg
                        or m.rectangle
                        or not 0 < angle < 90
                        or (profile and profile.attitude)
                        or (ground and (ground.route or ground.horizon))
                        or (m.mode == "fixed" and e and sid in e.sensors and e.sensors[sid].optics)
                    ):
                        gaps.append(
                            label + sid + " / nonconical, moving or oriented geometry excluded"
                        )
                        continue
                    site = s.facilities[target]
                    loc = site.location
                    root.ExecuteCommand(f"New / */Facility F{j}")
                    ground_obj = root.GetObjectFromPath(f"*/Facility/F{j}")
                    ground_obj.UseTerrain = False
                    ground_obj.Position.AssignGeodetic(
                        loc.latitude_deg, loc.longitude_deg, loc.ellipsoid_height_m
                    )
                    root.ExecuteCommand(
                        f"SetConstraint */Facility/F{j} ElevationAngle Min {site.minimum_elevation_deg}"
                    )
                    root.ExecuteCommand(f"New / */Satellite/S0/Sensor C{j}")
                    sen = root.GetObjectFromPath(f"*/Satellite/S0/Sensor/C{j}")
                    sen.CommonTasks.SetPatternSimpleConic(angle, 0.1)
                    access = sen.GetAccessToObject(ground_obj)
                    access.ComputeAccess()
                    output = case.report["result"]["steps"][pair]["output"]
                    core = [
                        [time_delta(span.start, w["start"]), time_delta(span.start, w["end"])]
                        for w in output.get("geometric_windows", output["windows"])
                    ]
                    events(
                        label + sid + " / " + target + " access s",
                        core,
                        intervals(access, "Access Data", span.seconds),
                        0.1,
                    )
                    site_pos = np.array(ground_obj.Position.QueryCartesian(), dtype=float)
                    actual = site_axes(loc)[0]
                    rows.append(
                        compare(
                            label + sid + " station m",
                            [float(np.linalg.norm(site_pos - actual))],
                            [0.0],
                            1.0,
                        )
                    )
    return rows, sorted(set(gaps))
