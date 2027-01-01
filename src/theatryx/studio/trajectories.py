"""Explicit trajectory and Earth-orientation inputs for observation and playback."""

import csv
import hashlib
import io
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import erfa
import numpy as np
from astropy import units as u
from astropy.time import Time
from astropy.utils import iers
from pydantic import TypeAdapter
from sgp4.api import SGP4_ERRORS, WGS72, Satrec

from ..contracts import Capability, Contract, NoParameters
from ..packages import Station, UtcTime
from .gp import GPOrbit
from .models import TLE, EarthDay, EarthOrientation, Interval, Mount, Orbit, StateSeries
from .science import (
    DEPS,
    Ephemeris,
    ExplainedSample,
    ObservationSettings,
    PathOutput,
    StateProvider,
    Vector,
    Window,
    earth_data,
    evaluate_pair,
)


def read_cartesian_csv(text: str) -> StateSeries:
    """Earth-centered GCRS positions and inertial velocities with explicit UTC instants."""
    records = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    keys = ["time_utc", "x_m", "y_m", "z_m", "vx_m_s", "vy_m_s", "vz_m_s"]
    if records.fieldnames != keys:
        raise ValueError("CSV header must be " + ",".join(keys))
    rows: list[list[float]] = []
    tags: list[str] = []
    validator = TypeAdapter(UtcTime)
    for row in records:
        if len(tags) >= 40000 or None in row:
            raise ValueError("Unsupported CSV row length or count")
        tags.append(validator.validate_python(row[keys[0]]))
        rows.append([0.0, *(float(row[key]) for key in keys[1:])])
    if len(tags) < 2:
        raise ValueError("At least two ephemeris samples are required")
    earth_data()
    times = Time(tags, scale="utc").tai
    for values, offset in zip(rows, (times - times[0]).sec, strict=True):
        values[0] = round(float(offset), 6)
    return StateSeries(
        frame="GCRS", epoch=tags[0], interpolation="linear", units="m,m/s", rows=rows
    )


def pin_earth(interval: Interval, raw: bytes | None = None) -> EarthOrientation:
    """Embed just the IERS A rows required to interpolate the supplied interval."""
    earth_data()
    with TemporaryDirectory() as folder:
        path = Path(iers.IERS_A_FILE)
        if raw is not None:
            path = Path(folder) / "finals2000A.all"
            path.write_bytes(raw)
        try:
            table = iers.IERS_A.read(str(path))
        except (ValueError, IndexError, KeyError, TypeError) as exc:
            raise ValueError("Expected a readable IERS finals2000A bulletin") from exc
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    a, b = [math.floor(Time(tag, scale="utc").mjd) for tag in (interval.start, interval.end)]
    mjds = table["MJD"].to_value(u.d)
    subset = table[(mjds >= a) & (mjds <= b + 1)]
    if len(subset) != b - a + 2:
        raise ValueError("Earth-orientation file does not span the requested interval")
    days = []
    for row in subset:
        flags = {row["UT1Flag"], row["PolPMFlag"]}
        if not flags <= {"B", "I", "P"}:
            raise ValueError("Unknown IERS quality flag")
        days.append(
            EarthDay(
                mjd=int(row["MJD"].value),
                ut1_utc_s=float(row["UT1_UTC"].value),
                pole_x_arcsec=float(row["PM_x"].value),
                pole_y_arcsec=float(row["PM_y"].value),
                status="predicted" if "P" in flags else "observed" if "I" in flags else "final",
            )
        )
    return EarthOrientation(source="IERS finals2000A", file_sha256=digest, days=days)


class Trajectory(Contract):
    elements: Orbit | TLE | StateSeries | GPOrbit
    orientation: EarthOrientation | None


class TrajectoryInputs(Contract):
    interval: Interval
    orbit: Trajectory


class ObservationInputs(TrajectoryInputs):
    station: Station
    mount: Mount


class ExtendedOutput(Contract):
    windows: list[Window]
    samples: list[ExplainedSample]
    earth_orientation_sha256: str
    earth_orientation_status: list[str]


class TabulatedOrTLE:
    def __init__(self, orbit: StateSeries | TLE | GPOrbit, interval: Interval, table: iers.IERS):
        self.table = table
        self.start = Time(interval.start, scale="utc")
        end = Time(interval.end, scale="utc")
        if abs((end.tai - self.start.tai).sec - interval.seconds) > 1e-5:
            raise ValueError("Divide intervals at a UTC leap second")
        self.satellite = None
        self.offset = 0.0
        self.rows: Vector = np.empty((0, 7))
        if isinstance(orbit, GPOrbit):
            self.satellite = orbit.propagator()
        elif isinstance(orbit, TLE):
            from sgp4.earth_gravity import wgs72
            from sgp4.io import twoline2rv

            # The reference parser validates fixed-column syntax before the fast evaluator.
            twoline2rv(orbit.line1, orbit.line2, wgs72)
            self.satellite = Satrec.twoline2rv(orbit.line1, orbit.line2, WGS72)
        else:
            self.rows = np.array(orbit.rows)
            self.offset = float((self.start.tai - Time(orbit.epoch, scale="utc").tai).sec)
            if (
                self.offset < self.rows[0, 0] - 1e-8
                or self.offset + interval.seconds > self.rows[-1, 0] + 1e-8
            ):
                raise ValueError(
                    "Study extends beyond the supplied ephemeris. Adjust the interval."
                )

    def state(self, seconds: Vector) -> tuple[Vector, Vector, Vector]:
        times = self.start + seconds * u.s
        dut, status = self.table.ut1_utc(times, return_status=True)
        if np.any(status < 0):
            raise ValueError("Earth orientation does not cover the requested times")
        times.delta_ut1_utc = dut
        xp, yp = self.table.pm_xy(times)
        if self.satellite is not None:
            code, pos, vel = self.satellite.sgp4_array(times.utc.jd1, times.utc.jd2)
            if np.any(code):
                raise ValueError(SGP4_ERRORS.get(int(code[code != 0][0]), "SGP4 propagation error"))
            pos = pos * 1000
            vel = vel * 1000
            polar = erfa.pom00(xp.to_value(u.rad), yp.to_value(u.rad), 0)
            rotation = erfa.c2tcio(np.eye(3), erfa.gmst82(times.ut1.jd1, times.ut1.jd2), polar)
        else:
            vals = np.column_stack(
                [
                    np.interp(self.offset + seconds, self.rows[:, 0], self.rows[:, i])
                    for i in range(1, 7)
                ]
            )
            pos, vel = vals[:, :3], vals[:, 3:]
            rotation = erfa.c2t06a(
                times.tt.jd1,
                times.tt.jd2,
                times.ut1.jd1,
                times.ut1.jd2,
                xp.to_value(u.rad),
                yp.to_value(u.rad),
            )
        norm = np.cross(pos, vel)
        lengths = np.linalg.norm(norm, axis=1)
        if np.any(lengths == 0) or np.any(np.linalg.norm(pos, axis=1) == 0):
            raise ValueError("Trajectory has an undefined orbital frame")
        fixed = np.einsum("nij,nj->ni", rotation, pos)
        normal = np.einsum("nij,nj->ni", rotation, norm / lengths[:, None])
        along = np.cross(normal, fixed / np.linalg.norm(fixed, axis=1)[:, None])
        return fixed, along, normal


def provider(inputs: TrajectoryInputs) -> tuple[StateProvider, str, list[str]]:
    from .execution import reuse

    key = inputs.interval.model_dump_json(), inputs.orbit.model_dump_json()
    return reuse(("trajectory", *key), 8192 + len(key[1]) * 12, lambda: _provider(inputs))


def _provider(inputs: TrajectoryInputs) -> tuple[StateProvider, str, list[str]]:
    table, digest = earth_data()
    flags = ["final"]
    orientation = inputs.orbit.orientation
    if orientation is not None:
        days = orientation.days
        table = iers.IERS(
            {
                "MJD": [d.mjd for d in days] * u.day,
                "UT1_UTC": [d.ut1_utc_s for d in days] * u.s,
                "PM_x": [d.pole_x_arcsec for d in days] * u.arcsec,
                "PM_y": [d.pole_y_arcsec for d in days] * u.arcsec,
            }
        )
        digest = orientation.file_sha256
        flags = sorted({d.status for d in days})
    orbit = inputs.orbit.elements
    state: StateProvider = (
        Ephemeris(orbit, inputs.interval, table)
        if isinstance(orbit, Orbit)
        else TabulatedOrTLE(orbit, inputs.interval, table)
    )
    return state, digest, flags


def orbit_evidence(
    orbit: Orbit | StateSeries | TLE | GPOrbit, interval: Interval
) -> dict[str, Any]:
    """Describe the executed branch and UTC calendar offsets, not an accuracy estimate."""
    if isinstance(orbit, Orbit):
        if orbit.propagator:
            return {
                "model": "Secular J2",
                "basis": "First-order mean elements in GCRS with WGS 84 GM.",
                "limits": "No short-period terms, drag or third-body forces.",
            }
        return {
            "model": "Two-body design orbit",
            "basis": "Unperturbed GCRS two-body motion with WGS 84 GM and IAU 2006/2000A rotation to ITRS.",
            "limits": "No drag, nonspherical gravity or other perturbations.",
        }
    if isinstance(orbit, StateSeries):
        return {
            "model": "Tabulated states",
            "basis": "Piecewise linear GCRS position and velocity interpolation and IAU 2006/2000A rotation to ITRS.",
            "limits": "No extrapolation. Interpolation error depends on curvature and cadence.",
        }
    if isinstance(orbit, GPOrbit):
        epoch = datetime.fromisoformat(orbit.elements.EPOCH.removesuffix("Z")).replace(tzinfo=UTC)
    else:
        from sgp4.conveniences import sat_epoch_datetime

        epoch = sat_epoch_datetime(Satrec.twoline2rv(orbit.line1, orbit.line2, WGS72))
    return {
        "model": "SGP4",
        "basis": "Vallado SGP4 WGS-72, TEME, GMST82 and polar motion to ITRS.",
        "limits": "Review element age and maneuvers. Epoch separation does not bound prediction error.",
        "epoch_utc": epoch.isoformat().replace("+00:00", "Z"),
        "start_offset_days": (datetime.fromisoformat(interval.start) - epoch) / timedelta(days=1),
        "end_offset_days": (datetime.fromisoformat(interval.end) - epoch) / timedelta(days=1),
    }


def preview_path(inputs: TrajectoryInputs, _: NoParameters) -> PathOutput:
    state = provider(inputs)[0]
    segments = max(240, math.ceil(inputs.interval.seconds / 30))
    if segments > 12000:
        raise ValueError("Shorten the scene interval for trajectory playback")
    seconds = np.linspace(0, inputs.interval.seconds, segments + 1)
    pos, along, norm = state.state(seconds)
    return PathOutput(
        frame="ITRS",
        position_unit="m",
        time_offsets_s=seconds.tolist(),
        positions=pos.tolist(),
        along_track=along.tolist(),
        orbit_normal=norm.tolist(),
    )


def observe(
    inputs: ObservationInputs, settings: ObservationSettings, *, include_samples: bool = False
) -> ExtendedOutput:
    state, digest, flags = provider(inputs)
    samples, windows = evaluate_pair(
        state,
        inputs.interval,
        inputs.station,
        inputs.mount,
        settings,
        include_samples=include_samples,
    )
    return ExtendedOutput(
        windows=windows,
        samples=samples,
        earth_orientation_sha256=digest,
        earth_orientation_status=flags,
    )


BASIS = (
    "TLEs use Vallado SGP4 WGS-72, TEME, GMST82 and polar motion. Earth-centered ICRF series use piecewise linear Cartesian state interpolation and GCRS to ITRS rotation.",
)
LIMITS = (
    "Geometric opportunities only. No extrapolation of tabulated positions. TLE accuracy depends on age and maneuvers. Predicted Earth orientation is provisional. Short windows or gaps can escape event sampling.",
)
EVIDENCE = ("docs/STUDIO.md", "tests/test_studio_import_release.py")
TRACK = Capability(
    "studio.source_trajectory",
    "1",
    "Playback from the selected trajectory",
    TrajectoryInputs,
    NoParameters,
    PathOutput,
    preview_path,
    BASIS,
    LIMITS,
    EVIDENCE,
    dependencies=(*DEPS, "sgp4"),
    license_expression="Apache-2.0",
)
OBSERVE = Capability(
    "studio.source_observation",
    "1",
    "Point observations with an explicit trajectory",
    ObservationInputs,
    ObservationSettings,
    ExtendedOutput,
    observe,
    BASIS,
    LIMITS,
    EVIDENCE,
    dependencies=(*DEPS, "sgp4"),
    license_expression="Apache-2.0",
)
