"""Opt-in two-endpoint observations. Vector operations are in ITRS metres."""

import math
from datetime import datetime, timedelta
from typing import Any, NamedTuple

import erfa
import numpy as np
from astropy import units as u
from astropy.coordinates import get_sun
from astropy.time import Time
from numpy.typing import NDArray
from pydantic import Field, SerializerFunctionWrapHandler, model_serializer

from ..contracts import Capability, Contract, NoParameters
from ..packages import A_M, E2
from .execution import BLOCK, checkpoint, reuse
from .models import (
    ConstellationMember,
    EarthOrientation,
    Facility,
    Instrument,
    Interval,
    PlatformProfile,
    Satellite,
    Scenario,
    Sensor,
    Settings,
)
from .performance import OPTICS, RADIO, optical_values, radio_values
from .routes import time_delta
from .science import DEPS, ExplainedSample, Vector, Window, earth_data, grid
from .trajectories import Trajectory, TrajectoryInputs, provider


class Endpoint(Contract):
    body: Facility | ConstellationMember | Satellite
    profile: PlatformProfile
    orientation: EarthOrientation | None


class Payload(Contract):
    sensor: Sensor
    instrument: Instrument


class Inputs(Contract):
    interval: Interval
    observer: Endpoint
    target: Endpoint
    payload: Payload


class Sample(ExplainedSample):
    metrics: dict[str, float]
    margins: dict[str, float]
    failures: list[str]


class Output(Contract):
    samples: list[Sample]
    windows: list[Window]
    geometric_windows: list[Window]
    capacity_mb: float | None
    orientation_sha256: list[str]
    motion_version: str = "1"
    performance_models: dict[str, str]
    rate_segments: list[tuple[float, float, float]] = Field(default_factory=list)

    @model_serializer(mode="wrap")
    def portable(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if not self.rate_segments:
            data.pop("rate_segments", None)
        return data


def bindings(s: Scenario, sid: str, target: str) -> dict[str, Any]:
    e = s.engineering
    assert e is not None
    sensor = s.sensors[sid]

    def endpoint(key: str) -> Endpoint:
        return Endpoint(
            body=s.facilities.get(key) or s.satellites[key],
            profile=e.platforms.get(key, PlatformProfile()),
            orientation=s.earth_orientation if key in s.satellites else None,
        )

    return {
        "observer": endpoint(sensor.platform).model_dump(),
        "target": endpoint(target).model_dump(),
        "payload": Payload(sensor=sensor, instrument=e.sensors.get(sid, Instrument())).model_dump(),
    }


class Pose(NamedTuple):
    pos: Vector
    up: Vector
    first: Vector
    second: Vector


def dot(a: Vector, b: Vector) -> Vector:
    return np.asarray(np.sum(a * b, axis=1), dtype=float)


def unit(a: Vector) -> Vector:
    return np.asarray(a / np.linalg.norm(a, axis=1)[:, None], dtype=float)


def rotate(a: Vector, b: Vector, deg: Vector) -> tuple[Vector, Vector]:
    t = np.radians(deg)[:, None]
    return np.cos(t) * a + np.sin(t) * b, np.cos(t) * b - np.sin(t) * a


class Motion:
    def __init__(self, endpoint: Endpoint, interval: Interval):
        self.key = endpoint.model_dump_json(), interval.model_dump_json()
        self.body = endpoint.body
        self.profile = endpoint.profile
        self.interval = interval
        self.digest = ""
        self.orbit = None
        if isinstance(self.body, Satellite):
            self.orbit, self.digest, _ = provider(
                TrajectoryInputs(
                    interval=interval,
                    orbit=Trajectory(elements=self.body.orbit, orientation=endpoint.orientation),
                )
            )
        self.route_times = [time_delta(interval.start, w.time) for w in self.profile.route]
        self.att_times = [time_delta(interval.start, w.time) for w in self.profile.attitude]

    def pose(self, t: Vector) -> Pose:
        checkpoint()
        return reuse(
            ("pose", self.key, t.dtype.str, t.tobytes()),
            len(t) * 104 + len(self.key[0]),
            lambda: self._pose(t),
        )

    def _pose(self, t: Vector) -> Pose:
        if self.orbit:
            pos, f, s = self.orbit.state(t)
            return Pose(pos, -unit(pos), f, s)
        assert isinstance(self.body, Facility)
        loc = self.body.location
        r = self.profile.route
        if r:
            lat = np.radians(np.interp(t, self.route_times, [w.latitude_deg for w in r]))
            lon = np.interp(
                t, self.route_times, np.unwrap(np.radians([w.longitude_deg for w in r]))
            )
            h = np.interp(t, self.route_times, [w.height_m for w in r])
        else:
            lat, lon, h = [
                np.full_like(t, x, dtype=float)
                for x in (
                    math.radians(loc.latitude_deg),
                    math.radians(loc.longitude_deg),
                    loc.ellipsoid_height_m,
                )
            ]
        up = np.column_stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
        east = np.column_stack([-np.sin(lon), np.cos(lon), np.zeros_like(t)])
        n = A_M / np.sqrt(1 - E2 * up[:, 2] ** 2)
        pos = (n + h)[:, None] * up
        pos[:, 2] -= n * E2 * up[:, 2]
        return Pose(pos, up, np.cross(up, east), east)

    def attitude(self, t: Vector, p: Pose) -> Pose:
        rows = self.profile.attitude
        if not rows:
            return p

        def angles(name: str) -> Vector:
            return np.asarray(
                np.interp(
                    t,
                    self.att_times,
                    np.degrees(np.unwrap(np.radians([getattr(w, name) for w in rows]))),
                ),
                dtype=float,
            )

        f, s = rotate(p.first, p.second, angles("yaw_deg"))
        v, f = rotate(p.up, f, angles("pitch_deg"))
        v, s = rotate(v, s, angles("roll_deg"))
        return Pose(p.pos, v, f, s)


class ProfileInputs(Contract):
    endpoint: Endpoint
    interval: Interval


class MotionSamples(Contract):
    time_offsets_s: list[float]
    positions: list[list[float]]
    vertical: list[list[float]]
    first: list[list[float]]
    second: list[list[float]]


def preview(inputs: ProfileInputs, _: NoParameters) -> MotionSamples:
    platform = Motion(inputs.endpoint, inputs.interval)
    duration = inputs.interval.seconds
    times = np.unique(
        [
            0.0,
            duration,
            *[k for k in platform.route_times + platform.att_times if 0 < k < duration],
            *np.linspace(0, duration, 241),
        ]
    )
    pose = platform.attitude(times, platform.pose(times))
    return MotionSamples(
        time_offsets_s=times.tolist(),
        positions=pose.pos.tolist(),
        vertical=pose.up.tolist(),
        first=pose.first.tolist(),
        second=pose.second.tolist(),
    )


PROFILE = Capability(
    "studio.motion_profile",
    "1",
    "Sample position and oriented axes in ITRS",
    ProfileInputs,
    NoParameters,
    MotionSamples,
    preview,
    ("Timed local routes and yaw, pitch and roll profiles. Metres and UTC.",),
    ("Preview samples are for display. Use the solver for event times.",),
    ("docs/STUDIES.md", "tests/test_operations.py"),
    dependencies=DEPS + ("sgp4",),
    license_expression="Apache-2.0",
)


def solar_vector(t: Vector, interval: Interval) -> Vector:
    table, _ = earth_data()
    times = Time(interval.start, scale="utc") + t * u.s
    dut, status = table.ut1_utc(times, return_status=True)
    if np.any(status < 0):
        raise ValueError("Solar calculation requires installed Earth orientation coverage")
    times.delta_ut1_utc = dut
    xp, yp = table.pm_xy(times)
    rot = erfa.c2t06a(
        times.tt.jd1,
        times.tt.jd2,
        times.ut1.jd1,
        times.ut1.jd2,
        xp.to_value("rad"),
        yp.to_value("rad"),
    )
    return np.asarray(
        np.einsum("nij,jn->ni", rot, get_sun(times).cartesian.xyz.to_value("m")), dtype=float
    )


def illumination(t: Vector, interval: Interval, target: Pose) -> Vector:
    sun = solar_vector(t, interval)
    return np.asarray(
        np.degrees(np.arcsin(np.clip(dot(unit(sun - target.pos), target.up), -1, 1))), dtype=float
    )


def observe(inputs: Inputs, params: Settings, *, summary: bool = False) -> Output:
    checkpoint(pair=True)
    span = inputs.interval
    duration = span.seconds
    a, b = Motion(inputs.observer, span), Motion(inputs.target, span)
    m = inputs.payload.sensor.mount
    sensor = inputs.payload.instrument
    camera = sensor.optics
    radio = sensor.radio
    start = datetime.fromisoformat(span.start)
    tilt, bearing = np.radians([m.tilt_deg, m.bearing_deg])

    def utc(t: float) -> str:
        return (
            (start + timedelta(seconds=float(t)))
            .isoformat(timespec="microseconds")
            .replace("+00:00", "Z")
        )

    def state(t: Vector) -> tuple[Pose, Pose, Pose, Vector, Vector]:
        source, dest = a.pose(t), b.pose(t)
        local = a.attitude(t, source)
        delta = dest.pos - source.pos
        distance = np.linalg.norm(delta, axis=1)
        direction = delta / np.maximum(distance, 1.0e-9)[:, None]
        return source, dest, local, direction, distance

    def los(t: Vector) -> Vector:
        _, _, p, d, _ = state(t)
        return np.column_stack([dot(p.up, d), dot(p.first, d), dot(p.second, d)])

    def evaluate(t: Vector) -> tuple[dict[str, Vector], dict[str, Vector], NDArray[np.bool_]]:
        src, dst, p, d, dist = state(t)
        metrics: dict[str, Vector] = {"range_km": dist / 1000}
        axes = np.array([A_M, A_M, A_M * math.sqrt(1 - E2)])
        x, delta = src.pos / axes, (dst.pos - src.pos) / axes
        fraction = np.clip(-dot(x, delta) / np.maximum(dot(delta, delta), 1.0e-30), 0, 1)
        clearance = (np.linalg.norm(x + fraction[:, None] * delta, axis=1) - 1) * A_M
        # Suppress sub-micrometre roundoff at surface endpoints.
        margins: dict[str, Vector] = {
            "earth_clearance_m": np.where(abs(clearance) < 1e-6, 0, clearance),
            "separation_m": dist - 1.0e-6,
        }
        elevations = []
        for key, obj, frame, ray in (("observer", a, src, d), ("target", b, dst, -d)):
            if not isinstance(obj.body, Facility):
                continue
            el = np.degrees(np.arcsin(np.clip(dot(frame.up, ray), -1, 1)))
            az = np.degrees(np.arctan2(dot(frame.second, ray), dot(frame.first, ray))) % 360
            metrics[key + "_azimuth_deg"] = az
            metrics[key + "_elevation_deg"] = el
            if obj.profile.route and not obj.profile.horizon:
                continue
            mask = np.full_like(t, obj.body.minimum_elevation_deg)
            if obj.profile.horizon:
                table = np.asarray(obj.profile.horizon)
                mask = np.maximum(mask, np.interp(az, table[:, 0], table[:, 1], period=360))
            metrics[key + "_mask_deg"] = mask
            elevations.append((el, el - mask))
            margins[key + "_elevation_deg"] = el - mask
        if elevations:
            metrics["elevation_deg"], metrics["elevation_margin_deg"] = elevations[0]
            if len(elevations) > 1:
                use = elevations[1][1] < elevations[0][1]
                metrics["elevation_deg"] = np.where(use, elevations[1][0], elevations[0][0])
                metrics["elevation_margin_deg"] = np.minimum(elevations[0][1], elevations[1][1])
        else:
            metrics["elevation_deg"] = metrics.get(
                "observer_elevation_deg", np.degrees(np.arcsin(np.clip(dot(-src.up, d), -1, 1)))
            )
            metrics["elevation_margin_deg"] = np.zeros_like(t)
        horizontal = np.cos(bearing) * p.first + np.sin(bearing) * p.second
        axis = np.cos(tilt) * p.up + np.sin(tilt) * horizontal
        cosine = dot(d, axis)
        angle = np.degrees(np.arccos(np.clip(cosine, -1, 1)))
        limit = m.steering_limit_deg if m.mode == "tracking" else m.half_angle_deg
        pointing = limit - angle
        if m.mode == "fixed" and (camera or m.rectangle):
            side = -np.sin(bearing) * p.first + np.cos(bearing) * p.second
            top = -np.sin(tilt) * p.up + np.cos(tilt) * horizontal
            roll = math.radians(m.rectangle.roll_deg if m.rectangle else 0)
            w, h = limit, m.rectangle.vertical_half_angle_deg if m.rectangle else limit
            if camera:
                pitch = camera.pixel_um / 1000 / camera.focal_mm
                w, h = [
                    math.degrees(math.atan(n * pitch / 2))
                    for n in (camera.width_px, camera.height_px)
                ]
            pointing = np.minimum(
                w
                - abs(
                    np.degrees(
                        np.arctan2(dot(d, math.cos(roll) * side + math.sin(roll) * top), cosine)
                    )
                ),
                h
                - abs(
                    np.degrees(
                        np.arctan2(dot(d, -math.sin(roll) * side + math.cos(roll) * top), cosine)
                    )
                ),
            )
        metrics["off_axis_deg"] = angle if m.mode == "fixed" else np.maximum(0, -pointing)
        metrics["sensor_margin_deg"] = pointing
        margins["pointing_deg"] = pointing
        geometric = np.logical_and.reduce([v >= 0 for v in margins.values()])
        if sensor.min_range_km:
            margins["minimum_range_km"] = dist / 1000 - sensor.min_range_km
        if sensor.max_range_km:
            margins["maximum_range_km"] = sensor.max_range_km - dist / 1000
        if camera or sensor.tracking_deg_s:
            lo, hi = np.maximum(0, t - 0.05), np.minimum(duration, t + 0.05)
            rate = np.linalg.norm(los(hi) - los(lo), axis=1) / (hi - lo)
            metrics["tracking_deg_s"] = np.degrees(rate)
            if sensor.tracking_deg_s:
                margins["tracking_deg_s"] = sensor.tracking_deg_s - metrics["tracking_deg_s"]
            if camera:
                metrics.update(optical_values(camera, dist, rate))
                if camera.ground_projection:
                    from .fidelity import projection

                    if not isinstance(b.body, Facility):
                        raise ValueError("Ground projection requires a terrestrial target")
                    horizontal_axis = -np.sin(bearing) * p.first + np.cos(bearing) * p.second
                    if m.rectangle:
                        rot = math.radians(m.rectangle.roll_deg)
                        horizontal_axis = math.cos(rot) * horizontal_axis + math.sin(rot) * (
                            -np.sin(tilt) * p.up + np.cos(tilt) * horizontal
                        )
                    metrics.update(
                        projection(
                            src.pos, d if m.mode == "tracking" else axis, horizontal_axis, camera
                        )
                    )
                    margins["ground_intersection"] = metrics["ground_valid"] - 0.5
                    if camera.max_ground_m:
                        margins["ground_m"] = camera.max_ground_m - np.maximum(
                            metrics["ground_x_m"], metrics["ground_y_m"]
                        )
                if camera.max_smear_px:
                    margins["smear_px"] = camera.max_smear_px - metrics["uncompensated_smear_px"]
                if camera.min_sun_deg is not None:
                    if (
                        isinstance(b.body, Satellite)
                        or inputs.observer.orientation
                        or inputs.target.orientation
                    ):
                        raise ValueError(
                            "Solar elevation requires a terrestrial target and installed Earth orientation"
                        )
                    metrics["sun_deg"] = illumination(t, span, dst)
                    margins["sun_deg"] = metrics["sun_deg"] - camera.min_sun_deg
        if radio:
            metrics.update(radio_values(radio, np.maximum(dist, 1.0e-6), metrics["off_axis_deg"]))
            margins["link_db"] = metrics["link_margin_db"]
            if radio.rate_table:
                table = np.array(radio.rate_table)
                idx = np.searchsorted(table[:, 0], metrics["link_margin_db"], side="right")
                metrics["useful_mbps"] = np.r_[0, table[:, 1]][idx]
        return metrics, margins, geometric

    times = grid(duration, params.sample_step_s)
    checks = np.union1d(times, grid(duration, params.search_step_s))
    knots = a.route_times + b.route_times + a.att_times + b.att_times
    availability = []
    for label, items in (
        ("observer", a.profile.available),
        ("target", b.profile.available),
        ("sensor", sensor.available),
    ):
        if items:
            periods = [
                (time_delta(span.start, r.start), time_delta(span.start, r.end)) for r in items
            ]
            availability.append((label, periods))
            knots.extend(t for bounds in periods for t in bounds)
    checks = np.union1d(checks, [v for v in knots if 0 < v < duration])

    def visibility(t: Vector) -> tuple[NDArray[np.bool_], NDArray[np.bool_]]:
        raw = np.empty(len(t), dtype=bool)
        valid = np.empty_like(raw)
        for index in range(0, len(t), BLOCK):
            checkpoint()
            section = slice(index, index + BLOCK)
            _, margins, raw[section] = evaluate(t[section])
            valid[section] = np.logical_and.reduce([v >= 0 for v in margins.values()])
        return raw, valid

    raw, valid = visibility(checks)

    def intervals(geometric: bool) -> list[tuple[float, float]]:
        flags = raw if geometric else valid
        indexes = np.flatnonzero(flags[:-1] != flags[1:])
        lo, hi = checks[indexes].copy(), checks[indexes + 1].copy()
        while len(lo) and np.max(hi - lo) > params.tolerance_s:
            mid = (lo + hi) / 2
            geo, usable_flags = visibility(mid)
            visible = geo if geometric else usable_flags
            lower = visible == flags[indexes]
            lo, hi = np.where(lower, mid, lo), np.where(lower, hi, mid)
        bounds = ((lo + hi) / 2).tolist()
        if flags[0]:
            bounds.insert(0, 0.0)
        if flags[-1]:
            bounds.append(duration)
        return list(zip(bounds[::2], bounds[1::2], strict=True))

    def windows(spans: list[tuple[float, float]]) -> list[Window]:
        return [
            Window(
                start=utc(x),
                end=utc(y),
                duration_s=y - x,
                clipped_start=x == 0,
                clipped_end=y == duration,
            )
            for x, y in spans
            if utc(x) != utc(y)
        ]

    geometry = windows(intervals(True))
    allowed = intervals(False)
    for _, periods in availability:
        overlaps = sorted(
            (max(x, left), min(y, right))
            for x, y in allowed
            for left, right in periods
            if max(x, left) < min(y, right)
        )
        allowed = []
        for left, right in overlaps:
            if allowed and left <= allowed[-1][1]:
                allowed[-1] = (allowed[-1][0], max(right, allowed[-1][1]))
            else:
                allowed.append((left, right))
    dwell = max(sensor.dwell_s, camera.exposure_ms / 1000 if camera else 0.0)
    usable = windows([(left, right) for left, right in allowed if right - left >= dwell])
    segments: list[tuple[float, float, float]] = []
    if radio and radio.rate_table:
        for left, right in allowed:
            if right - left < dwell:
                continue
            points = np.r_[left, checks[(checks > left) & (checks < right)], right]
            levels = evaluate(points)[0]["link_margin_db"]
            edges = [left, right]
            for threshold, _ in radio.rate_table[1:]:
                flags = levels >= threshold
                idx = np.flatnonzero(flags[1:] != flags[:-1])
                if not len(idx):
                    continue
                lo, hi = points[idx], points[idx + 1]
                while np.max(hi - lo) > params.tolerance_s:
                    mid = (lo + hi) * 0.5
                    same = (evaluate(mid)[0]["link_margin_db"] >= threshold) == flags[idx]
                    lo, hi = np.where(same, mid, lo), np.where(same, hi, mid)
                edges.extend(((lo + hi) * 0.5).tolist())
            x = np.unique(edges)
            rates = evaluate((x[1:] + x[:-1]) * 0.5)[0]["useful_mbps"]
            segments.extend(zip(x[:-1].tolist(), x[1:].tolist(), rates.tolist(), strict=True))
    if summary:
        times = times[:0]
        metrics: dict[str, Vector] = {}
        margins: dict[str, Vector] = {}
    else:
        metrics, margins, _ = evaluate(times)
    for key, periods in availability:
        margins[key + "_available_s"] = np.maximum.reduce(
            [np.minimum(times - x, y - times) for x, y in periods]
        )
    if dwell:
        continuous = np.zeros_like(times)
        for left, right in allowed:
            continuous[(times >= left) & (times <= right)] = right - left
        margins["continuous_dwell_s"] = continuous - dwell
    samples = []
    for i, t in enumerate(times):
        if i % 1024 == 0:
            checkpoint()
        values = {k: float(v[i]) for k, v in metrics.items()}
        checks_at_time = {k: float(v[i]) for k, v in margins.items()}
        failures = [k for k, v in checks_at_time.items() if v < 0]
        samples.append(
            Sample(
                time=utc(t),
                elevation_deg=values["elevation_deg"],
                off_axis_deg=values["off_axis_deg"],
                elevation_margin_deg=values["elevation_margin_deg"],
                sensor_margin_deg=values["sensor_margin_deg"],
                limiting_constraint=", ".join(failures) or "All checks passed",
                observable=not failures,
                metrics=values,
                margins=checks_at_time,
                failures=failures,
            )
        )
    return Output(
        samples=samples,
        windows=usable,
        geometric_windows=geometry,
        rate_segments=segments,
        motion_version="2"
        if any(
            isinstance(x.body, Satellite) and getattr(x.body.orbit, "propagator", None)
            for x in (a, b)
        )
        else "1",
        capacity_mb=sum((hi - lo) * rate / 8 for lo, hi, rate in segments)
        if radio and radio.rate_table
        else sum(w.duration_s for w in usable) * radio.rate_mbps / 8
        if radio
        else None,
        performance_models={
            **({"studio.ground_sampling": "1"} if camera and camera.ground_projection else {}),
            **({"studio.margin_rate": "1"} if radio and radio.rate_table else {}),
            **(
                {
                    k.id: k.version
                    for k, enabled in ((RADIO, radio is not None), (OPTICS, camera is not None))
                    if enabled
                }
            ),
        },
        orientation_sha256=sorted({p.digest for p in (a, b) if p.digest}),
    )


ADVANCED = Capability(
    "studio.engineering_observation",
    "3",
    "Two-endpoint geometry, pointing, optical sampling and radio feasibility",
    Inputs,
    Settings,
    Output,
    observe,
    (
        "ITRS metres, UTC. Straight paths over the WGS 84 ellipsoid. Profiles interpolate in elapsed time.",
    ),
    (
        "Finite event grid. No terrain or atmospheric propagation. Local normal-plane optical estimates. Radio capacity assumes constant useful rate.",
    ),
    ("docs/STUDIES.md", "tests/test_operations.py"),
    dependencies=DEPS + ("sgp4",),
    license_expression="Apache-2.0",
)


def engineering_model(version: str) -> Capability[Any, Any, Any]:
    from dataclasses import replace

    if version == "3":
        return ADVANCED
    return replace(
        ADVANCED,
        version="4",
        assumptions=ADVANCED.assumptions
        + (
            "Optional secular J2 mean elements, ellipsoid detector projection and stepped useful link rates.",
        ),
        limitations=(
            "Finite search grids can miss events. No terrain, atmosphere, drag, optical response or interference.",
        ),
        verification=(
            "docs/FIDELITY.md",
            "tests/test_fidelity.py",
            "tests/test_verification_api.py",
        ),
    )
