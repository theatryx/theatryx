"""Trusted two-body trajectory and ideal point-observation packages. See docs/STUDIO.md."""

import hashlib
import math
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal, Protocol

import erfa
import numpy as np
from astropy.time import Time
from astropy.utils import iers
from numpy.typing import NDArray

from ..contracts import Capability, Contract, NoParameters
from ..packages import A_M, E2, Mask, Station
from .execution import BLOCK, checkpoint, reuse
from .models import Interval, Mount, Orbit, Settings

Vector = NDArray[np.float64]
GM = 3.986004418e14  # WGS 84 defining geocentric gravitational constant, m³/s².
MAX_EVALUATIONS = 200_000
DEPS = ("numpy", "astropy", "astropy-iers-data", "pyerfa")


@lru_cache(maxsize=1)
def earth_data() -> tuple[iers.IERS_B, str]:
    path = Path(iers.IERS_B_FILE)
    # Initialize Astropy's process-wide UTC leap table from installed data.
    with (
        iers.conf.set_temp("auto_download", False),
        iers.conf.set_temp("system_leap_second_file", str(iers.IERS_LEAP_SECOND_FILE)),
        iers.conf.set_temp("iers_leap_second_auto_url", ""),
        iers.conf.set_temp("ietf_leap_second_auto_url", ""),
    ):
        _ = Time("2000-01-01", scale="utc").tai
    return iers.IERS_B.open(str(path)), hashlib.sha256(path.read_bytes()).hexdigest()


def grid(duration: float, step: float) -> Vector:
    if duration / step > MAX_EVALUATIONS:
        raise ValueError("Increase the step or shorten the analysis interval")
    return np.append(np.arange(0.0, duration, step), duration)


class StateProvider(Protocol):
    def state(self, seconds: Vector) -> tuple[Vector, Vector, Vector]: ...


class Ephemeris:
    def __init__(self, orbit: Orbit, interval: Interval, table: iers.IERS | None = None):
        table = earth_data()[0] if table is None else table
        self.table = table
        end_date = (
            (datetime(1858, 11, 17) + timedelta(days=float(table["MJD"].value[-1])))
            .date()
            .isoformat()
        )
        for tag in (interval.start, interval.end):
            if not "1972-01-01" <= tag[:10] < end_date:
                raise ValueError(
                    f"Final Earth-orientation data support 1972-01-01 up to {end_date} (exclusive)"
                )
        self.start = Time(interval.start, scale="utc")
        end = Time(interval.end, scale="utc")
        _, status = table.ut1_utc(Time([self.start, end]), return_status=True)
        if np.any(status < 0):
            raise ValueError("Scenario dates exceed the installed final Earth-orientation data")
        elapsed = (end.tai - self.start.tai).sec
        if abs(elapsed - interval.seconds) > 1e-5:
            raise ValueError("Divide intervals at a UTC leap second")
        epoch = Time(orbit.epoch, scale="utc")
        self.epoch_offset = float((self.start.tai - epoch.tai).sec)
        self.a = orbit.semimajor_axis_km * 1000
        self.e = orbit.eccentricity
        self.mean = math.radians(orbit.mean_anomaly_deg)
        node, inc, peri = np.radians(
            [orbit.ascending_node_deg, orbit.inclination_deg, orbit.argument_of_periapsis_deg]
        )
        self.elements = node, inc, peri
        self.j2 = orbit.propagator == "j2"
        line = np.array([np.cos(node), np.sin(node), 0])
        transverse = np.array(
            [-np.sin(node) * np.cos(inc), np.cos(node) * np.cos(inc), np.sin(inc)]
        )
        self.p = np.cos(peri) * line + np.sin(peri) * transverse
        self.q = -np.sin(peri) * line + np.cos(peri) * transverse
        self.normal = np.cross(self.p, self.q)

    def state(self, seconds: Vector) -> tuple[Vector, Vector, Vector]:
        checkpoint()
        return reuse(
            ("state", self, seconds.dtype.str, seconds.tobytes()),
            len(seconds) * 80,
            lambda: self._state(seconds),
        )

    def _state(self, seconds: Vector) -> tuple[Vector, Vector, Vector]:
        inertial, _, normals = self.inertial(seconds)
        return self.terrestrial(seconds, inertial, normals)

    def inertial(self, seconds: Vector) -> tuple[Vector, Vector, Vector]:
        n = math.sqrt(GM / self.a**3)
        dt = self.epoch_offset + seconds
        p, q, normals = self.p, self.q, self.normal
        if self.j2:
            from .fidelity import j2_rates

            node, inc, peri = self.elements
            rn, rp, n = j2_rates(self.a, self.e, inc)
            r = node + rn * dt
            w = peri + rp * dt
            line = np.column_stack((np.cos(r), np.sin(r), np.zeros_like(r)))
            side = np.column_stack(
                (-np.sin(r) * np.cos(inc), np.cos(r) * np.cos(inc), np.full_like(r, np.sin(inc)))
            )
            p = np.cos(w)[:, None] * line + np.sin(w)[:, None] * side
            q = -np.sin(w)[:, None] * line + np.cos(w)[:, None] * side
            normals = np.cross(line, side)
        mean = (self.mean + n * dt + np.pi) % (2 * np.pi) - np.pi
        anomaly = mean.copy() if self.e < 0.8 else np.where(mean >= 0, np.pi, -np.pi)
        for _ in range(30):
            delta = (anomaly - self.e * np.sin(anomaly) - mean) / (1 - self.e * np.cos(anomaly))
            anomaly -= delta
            if np.max(np.abs(delta)) < 1e-13:
                break
        else:
            raise ValueError("Kepler equation failed to converge")
        inertial = self.a * (
            (np.cos(anomaly) - self.e)[:, None] * p
            + (math.sqrt(1 - self.e**2) * np.sin(anomaly))[:, None] * q
        )
        speed = math.sqrt(GM / self.a) / (1 - self.e * np.cos(anomaly))
        velocity = speed[:, None] * (
            -np.sin(anomaly)[:, None] * p + math.sqrt(1 - self.e**2) * np.cos(anomaly)[:, None] * q
        )
        return inertial, velocity, normals

    def terrestrial(
        self, seconds: Vector, inertial: Vector, normals: Vector
    ) -> tuple[Vector, Vector, Vector]:
        # Retain the table alongside its rotations so its identity cannot be recycled.
        _, rotation = reuse(
            (
                "rotation",
                self.start.utc.jd1,
                self.start.utc.jd2,
                id(self.table),
                seconds.dtype.str,
                seconds.tobytes(),
            ),
            len(seconds) * 80,
            lambda: (self.table, self._rotation(seconds)),
        )
        position = np.einsum("nij,nj->ni", rotation, inertial)
        normal = (
            rotation @ normals if normals.ndim == 1 else np.einsum("nij,nj->ni", rotation, normals)
        )
        radial = position / np.linalg.norm(position, axis=1)[:, None]
        return position, np.cross(normal, radial), normal

    def _rotation(self, seconds: Vector) -> Vector:
        from astropy import units

        t = self.start + seconds * units.s
        table = self.table
        dut, status = table.ut1_utc(t, return_status=True)
        if np.any(status < 0):
            raise ValueError("Earth-orientation table does not cover the requested times")
        t.delta_ut1_utc = dut
        xp, yp = table.pm_xy(t)
        rotation = erfa.c2t06a(
            t.tt.jd1, t.tt.jd2, t.ut1.jd1, t.ut1.jd2, xp.to_value("rad"), yp.to_value("rad")
        )
        return np.asarray(rotation, dtype=float)


class PathInputs(Contract):
    orbit: Orbit
    interval: Interval


class PathOutput(Contract):
    frame: Literal["ITRS"]
    position_unit: Literal["m"]
    time_offsets_s: list[float]
    positions: list[list[float]]
    along_track: list[list[float]]
    orbit_normal: list[list[float]]


def trajectory(inputs: PathInputs, _: NoParameters) -> PathOutput:
    orbit = inputs.orbit
    mean_motion = math.sqrt(GM / (orbit.semimajor_axis_km * 1000) ** 3)
    perigee_rate = mean_motion * math.sqrt(1 + orbit.eccentricity) / (1 - orbit.eccentricity) ** 1.5
    # Render with at most three degrees of orbital motion or Earth rotation per segment.
    segments = max(
        240, math.ceil(inputs.interval.seconds * (perigee_rate + 7.292115e-5) / math.radians(3))
    )
    if segments > 12000:
        raise ValueError("Shorten the scenario interval to preview this orbit")
    seconds = np.linspace(0, inputs.interval.seconds, segments + 1)
    position, along, normal = Ephemeris(inputs.orbit, inputs.interval).state(seconds)
    return PathOutput(
        frame="ITRS",
        position_unit="m",
        time_offsets_s=seconds.tolist(),
        positions=position.tolist(),
        along_track=along.tolist(),
        orbit_normal=normal.tolist(),
    )


class PairInputs(PathInputs):
    station: Station
    mount: Mount


class ObservationSettings(Settings):
    ground_sensor: bool
    minimum_elevation_deg: Mask


class Sample(Contract):
    time: str
    elevation_deg: float
    off_axis_deg: float
    limiting_constraint: str
    observable: bool


class ExplainedSample(Sample):
    elevation_margin_deg: float
    sensor_margin_deg: float


class Window(Contract):
    start: str
    end: str
    duration_s: float
    clipped_start: bool
    clipped_end: bool


class PairOutput(Contract):
    samples: list[Sample]
    windows: list[Window]
    iers_b_sha256: str


def site_axes(site: Station) -> tuple[Vector, Vector, Vector, Vector]:
    lat, lon = np.radians([site.latitude_deg, site.longitude_deg])
    up = np.array([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
    east = np.array([-np.sin(lon), np.cos(lon), 0])
    radius = A_M / math.sqrt(1 - E2 * np.sin(lat) ** 2)
    position = (radius + site.ellipsoid_height_m) * up
    position[2] -= radius * E2 * np.sin(lat)
    return position, up, np.cross(up, east), east


def observation(
    inputs: PairInputs, params: ObservationSettings, *, include_samples: bool = False
) -> PairOutput:
    ephemeris = reuse(
        ("design", inputs.orbit.model_dump_json(), inputs.interval.model_dump_json()),
        8192,
        lambda: Ephemeris(inputs.orbit, inputs.interval),
    )
    samples, windows = evaluate_pair(
        ephemeris,
        inputs.interval,
        inputs.station,
        inputs.mount,
        params,
        include_samples=include_samples,
    )
    return PairOutput(samples=[*samples], windows=windows, iers_b_sha256=earth_data()[1])


def evaluate_pair(
    ephemeris: StateProvider,
    interval: Interval,
    station: Station,
    mount: Mount,
    params: ObservationSettings,
    *,
    include_samples: bool = False,
) -> tuple[list[ExplainedSample], list[Window]]:
    checkpoint(pair=True)
    position, up, north, east = reuse(
        ("axes", station.model_dump_json()), 512, lambda: site_axes(station)
    )
    tilt, bearing = np.radians([mount.tilt_deg, mount.bearing_deg])
    duration = interval.seconds
    start = datetime.fromisoformat(interval.start)

    def utc(seconds: float) -> str:
        return (
            (start + timedelta(seconds=float(seconds)))
            .isoformat(timespec="microseconds")
            .replace("+00:00", "Z")
        )

    def evaluate(seconds: Vector) -> tuple[Vector, Vector, Vector, Vector, Vector]:
        satellite, along, normal = ephemeris.state(seconds)
        ray = satellite - position
        ray /= np.linalg.norm(ray, axis=1)[:, None]
        elevation = np.degrees(np.arcsin(np.clip(ray @ up, -1, 1)))
        if params.ground_sensor:
            vertical, first, second, direction = up, north, east, ray
        else:
            nadir = -satellite / np.linalg.norm(satellite, axis=1)[:, None]
            vertical, first, second, direction = nadir, along, normal, -ray
        horizontal = np.cos(bearing) * first + np.sin(bearing) * second
        axis = np.cos(tilt) * vertical + np.sin(tilt) * horizontal
        cosine = direction @ axis if params.ground_sensor else np.sum(direction * axis, axis=1)
        separation = np.degrees(np.arccos(np.clip(cosine, -1, 1)))
        limit = mount.half_angle_deg if mount.mode == "fixed" else mount.steering_limit_deg
        sensor_margin = limit - separation
        if mount.rectangle and mount.mode == "fixed":
            side = -np.sin(bearing) * first + np.cos(bearing) * second
            top = -np.sin(tilt) * vertical + np.cos(tilt) * horizontal
            roll = np.radians(mount.rectangle.roll_deg)
            x = direction * (np.cos(roll) * side + np.sin(roll) * top)
            y = direction * (-np.sin(roll) * side + np.cos(roll) * top)
            sensor_margin = np.minimum(
                mount.half_angle_deg - abs(np.degrees(np.arctan2(x.sum(axis=1), cosine))),
                mount.rectangle.vertical_half_angle_deg
                - abs(np.degrees(np.arctan2(y.sum(axis=1), cosine))),
            )
        horizon_margin = elevation - params.minimum_elevation_deg
        off_axis = separation if mount.mode == "fixed" else np.maximum(0, -sensor_margin)
        return (
            np.minimum(horizon_margin, sensor_margin),
            elevation,
            off_axis,
            horizon_margin,
            sensor_margin,
        )

    times = grid(duration, params.sample_step_s)
    checks = grid(duration, params.search_step_s)
    if include_samples:
        # Model 2 brackets changes on every evaluated instant, including display samples.
        checks = np.union1d(checks, times)

    def visibility(t: Vector) -> NDArray[np.bool_]:
        flags = np.empty(len(t), dtype=bool)
        for start_index in range(0, len(t), BLOCK):
            checkpoint()
            section = slice(start_index, start_index + BLOCK)
            flags[section] = evaluate(t[section])[0] >= 0
        return flags

    visible = visibility(checks)
    switches = np.flatnonzero(visible[:-1] != visible[1:])
    lo, hi = checks[switches].copy(), checks[switches + 1].copy()
    if len(switches):
        while np.max(hi - lo) > params.tolerance_s:
            mid = (lo + hi) / 2
            lower = visibility(mid) == visible[switches]
            lo, hi = np.where(lower, mid, lo), np.where(lower, hi, mid)
    boundaries = ((lo + hi) / 2).tolist()
    if visible[0]:
        boundaries.insert(0, 0.0)
    if visible[-1]:
        boundaries.append(duration)
    windows = [
        Window(
            start=utc(a),
            end=utc(b),
            duration_s=b - a,
            clipped_start=a == 0,
            clipped_end=b == duration,
        )
        for a, b in zip(boundaries[::2], boundaries[1::2], strict=True)
    ]
    margin, elevation, off_axis, horizon, sensor_margins = evaluate(times)
    samples = [
        ExplainedSample(
            time=utc(t),
            elevation_deg=float(el),
            off_axis_deg=float(angle),
            limiting_constraint="facility mask"
            if mask <= sensor_margin
            else ("field of view" if mount.mode == "fixed" else "steering limit"),
            observable=bool(m >= 0),
            elevation_margin_deg=float(mask),
            sensor_margin_deg=float(sensor_margin),
        )
        for t, el, angle, mask, m, sensor_margin in zip(
            times, elevation, off_axis, horizon, margin, sensor_margins, strict=True
        )
    ]
    return samples, windows


BASIS = (
    "Two-body bound design orbit in GCRS; IAU 2006/2000A rotation with pinned final IERS B UT1 and polar motion.",
)
LIMITS = (
    "Ideal point geometry. Omits perturbations, terrain, refraction, sensor sensitivity and slew dynamics.",
)
EVIDENCE = ("docs/STUDIO.md", "tests/test_studio_science.py")
PATH = Capability(
    "studio.trajectory",
    "1",
    "Earth-fixed design orbit for display",
    PathInputs,
    NoParameters,
    PathOutput,
    trajectory,
    BASIS,
    LIMITS,
    EVIDENCE,
    dependencies=DEPS,
    license_expression="Apache-2.0",
)
OBSERVATION = Capability(
    "studio.observation",
    "1",
    "Point observation opportunities for one sensor and platform",
    PairInputs,
    ObservationSettings,
    PairOutput,
    observation,
    BASIS,
    LIMITS
    + (
        "A window or gap shorter than the event check spacing can be missed. Each tracking pair is independent.",
    ),
    EVIDENCE,
    dependencies=DEPS,
    license_expression="Apache-2.0",
)
