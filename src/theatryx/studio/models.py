"""Portable authoring document and named scientific inputs for Studio v1."""

from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Any, Literal, Self

from pydantic import Field, SerializerFunctionWrapHandler, model_serializer, model_validator

from ..contracts import Contract
from ..mission import Name
from ..packages import Mask, Station, UtcTime
from .gp import GPOrbit

Label = Annotated[str, Field(min_length=1, max_length=150, pattern=r"\S")]
MAX_SCENE_SATELLITES = 100


class Interval(Contract):
    start: UtcTime
    end: UtcTime

    @property
    def seconds(self) -> float:
        return (
            datetime.fromisoformat(self.end) - datetime.fromisoformat(self.start)
        ).total_seconds()

    @model_validator(mode="after")
    def chronological(self) -> Self:
        if self.seconds <= 0:
            raise ValueError("End must follow start")
        return self


class Orbit(Contract):
    propagator: Literal["j2"] | None = None

    @model_serializer(mode="wrap")
    def portable(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for key in ["propagator"]:
            if not data.get(key):
                data.pop(key, None)
        return data

    frame: Literal["GCRS"]
    epoch: UtcTime
    semimajor_axis_km: float = Field(gt=0)
    eccentricity: float = Field(ge=0, lt=0.95)
    inclination_deg: float = Field(ge=0, le=180)
    ascending_node_deg: float = Field(ge=0, lt=360)
    argument_of_periapsis_deg: float = Field(ge=0, lt=360)
    mean_anomaly_deg: float = Field(ge=0, lt=360)

    @model_validator(mode="after")
    def above_earth(self) -> Self:
        from ..packages import A_M

        if self.semimajor_axis_km * (1 - self.eccentricity) <= A_M / 1000:
            raise ValueError("Perigee must exceed the WGS 84 equatorial radius")
        return self


class Facility(Contract):
    name: Label
    role: Literal["Facility", "Place", "Target"] = "Facility"
    location: Station
    minimum_elevation_deg: Mask


class TLE(Contract):
    frame: Literal["TEME"]
    line1: str = Field(min_length=69, max_length=69)
    line2: str = Field(min_length=69, max_length=69)

    @model_validator(mode="after")
    def check_lines(self) -> Self:
        for index, line in enumerate((self.line1, self.line2), 1):
            checksum = (
                sum(int(c) if c.isascii() and c.isdigit() else int(c == "-") for c in line[:68])
                % 10
            )
            if (
                not line.isascii()
                or not line.startswith(str(index) + " ")
                or str(checksum) != line[-1]
            ):
                raise ValueError("TLE line number, ASCII encoding or checksum is invalid")
        if self.line1[2:7] != self.line2[2:7]:
            raise ValueError("TLE catalog numbers differ")
        return self


class StateSeries(Contract):
    frame: Literal["GCRS"]
    epoch: UtcTime
    interpolation: Literal["linear"]
    units: Literal["m,m/s"]
    # Each row contains seconds after epoch, x/y/z in m, vx/vy/vz in m/s.
    rows: list[Annotated[list[float], Field(min_length=7, max_length=7)]] = Field(
        min_length=2, max_length=40000
    )

    @model_validator(mode="after")
    def increasing(self) -> Self:
        if any(a[0] >= b[0] for a, b in zip(self.rows, self.rows[1:], strict=False)):
            raise ValueError("Ephemeris offsets must increase strictly")
        return self


class Satellite(Contract):
    name: Label
    orbit: Orbit | TLE | StateSeries | GPOrbit


class ConstellationMember(Satellite):
    constellation: Label


class Rectangle(Contract):
    vertical_half_angle_deg: float = Field(gt=0, lt=90)
    roll_deg: float = Field(ge=-180, le=180)


class Mount(Contract):
    mode: Literal["fixed", "tracking"]
    half_angle_deg: float = Field(gt=0, le=90)
    tilt_deg: float = Field(ge=0, le=180)
    bearing_deg: float = Field(ge=0, lt=360)
    steering_limit_deg: float = Field(ge=0, le=180)
    rectangle: Rectangle | None = None

    @model_validator(mode="after")
    def rectangular_width(self) -> Self:
        if self.rectangle and self.half_angle_deg >= 90:
            raise ValueError("Rectangular horizontal half-angle must be below 90 degrees")
        return self


class Sensor(Contract):
    name: Label
    platform: Name
    mount: Mount
    target: Name | None = None


class Settings(Contract):
    sample_step_s: float = Field(gt=0)
    search_step_s: float = Field(gt=0)
    tolerance_s: float = Field(ge=0.000001)

    @model_validator(mode="after")
    def resolution(self) -> Self:
        if self.tolerance_s >= self.search_step_s:
            raise ValueError("Boundary tolerance must be smaller than the search step")
        return self


class Analysis(Contract):
    name: Label
    sensors: list[Name]
    targets: list[Name]
    settings: Settings
    interval: Interval | None = None


class EarthDay(Contract):
    mjd: int
    ut1_utc_s: float
    pole_x_arcsec: float
    pole_y_arcsec: float
    status: Literal["final", "observed", "predicted"]


class EarthOrientation(Contract):
    source: Literal["IERS finals2000A"]
    file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    days: list[EarthDay] = Field(min_length=2, max_length=5000)

    @model_validator(mode="after")
    def consecutive(self) -> Self:
        if any(b.mjd != a.mjd + 1 for a, b in zip(self.days, self.days[1:], strict=False)):
            raise ValueError("Earth-orientation rows must cover consecutive UTC days")
        return self


class SourceObject(Contract):
    """A durable import inventory. Only explicitly mapped properties are retained."""

    name: Label
    kind: Label
    file: str
    sha256: str
    parent: Name | None = None
    target: Name | None = None
    fields: dict[str, str] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


Positive = Annotated[float, Field(gt=0)]
Nonnegative = Annotated[float, Field(ge=0)]


class Waypoint(Contract):
    time: UtcTime
    latitude_deg: float = Field(gt=-90, lt=90)
    longitude_deg: float = Field(ge=-180, le=180)
    height_m: Nonnegative


class Attitude(Contract):
    time: UtcTime
    roll_deg: float = Field(ge=-180, le=180)
    pitch_deg: float = Field(ge=-90, le=90)
    yaw_deg: float = Field(ge=-360, le=360)


class Power(Contract):
    eclipse: bool = False

    @model_serializer(mode="wrap")
    def portable(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for key in ["eclipse"]:
            if not data.get(key):
                data.pop(key, None)
        return data

    capacity_wh: Positive
    initial_wh: Nonnegative
    reserve_wh: Nonnegative
    generation_w: Nonnegative
    idle_w: Nonnegative
    generation_profile: list[list[float]] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def limits(self) -> Self:
        if not self.reserve_wh <= self.initial_wh <= self.capacity_wh:
            raise ValueError("Check battery reserve, initial charge and capacity")
        check_curve(self.generation_profile)
        return self


class Storage(Contract):
    capacity_mb: Positive
    initial_mb: Nonnegative

    @model_validator(mode="after")
    def limits(self) -> Self:
        if self.initial_mb > self.capacity_mb:
            raise ValueError("Initial storage exceeds capacity")
        return self


def check_curve(rows: list[list[float]], maximum: float | None = None) -> None:
    previous = -1.0
    for row in rows:
        if (
            len(row) != 2
            or min(row) < 0
            or row[0] <= previous
            or (maximum is not None and row[0] > maximum)
        ):
            raise ValueError(
                "Enter ordered pairs of nonnegative values with strictly increasing first column within range"
            )
        previous = row[0]


class Region(Contract):
    allowed: list[list[float]] = Field(default_factory=list, max_length=100)
    corridor: list[list[float]] = Field(default_factory=list, max_length=100)
    exclusion: list[list[float]] = Field(default_factory=list, max_length=100)


class PlatformProfile(Contract):
    region: Region | None = None
    kind: Literal["aircraft", "vessel", "vehicle", "fixed", "spacecraft"] | None = None
    route: list[Waypoint] = Field(default_factory=list, max_length=2000)
    attitude: list[Attitude] = Field(default_factory=list, max_length=2000)
    available: list[Interval] = Field(default_factory=list, max_length=100)
    horizon: list[list[float]] = Field(default_factory=list, max_length=360)
    slew_deg_s: Positive | None = None
    acceleration_deg_s2: Positive | None = None
    settle_s: Nonnegative = 0
    max_speed_mps: Positive | None = None
    max_climb_mps: Positive | None = None
    max_turn_deg_s: Positive | None = None
    power: Power | None = None
    storage: Storage | None = None

    @model_validator(mode="after")
    def profile(self) -> Self:
        if bool(self.route) != (self.kind in {"aircraft", "vessel", "vehicle"}):
            raise ValueError("A mobile platform needs a route and a vehicle type")
        if self.acceleration_deg_s2 and not self.slew_deg_s:
            raise ValueError("Specify slew rate with angular acceleration")
        check_curve(self.horizon, 359.999999)
        if any(row[1] > 90 for row in self.horizon):
            raise ValueError("Horizon exceeds 90 degrees")
        if not self.route and (
            self.region or self.max_speed_mps or self.max_climb_mps or self.max_turn_deg_s
        ):
            raise ValueError("Motion limits and regions require a mobile platform")
        if self.route:
            from .routes import validate_route

            validate_route(self)
        return self


class Optics(Contract):
    ground_projection: bool = False
    max_ground_m: Positive | None = None

    @model_serializer(mode="wrap")
    def portable(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for key in ["ground_projection", "max_ground_m"]:
            if not data.get(key):
                data.pop(key, None)
        return data

    focal_mm: Positive
    pixel_um: Positive
    width_px: int = Field(gt=0)
    height_px: int = Field(gt=0)
    exposure_ms: Positive
    min_sun_deg: float | None = Field(default=None, ge=-90, le=90)
    max_smear_px: Positive | None = None


class Radio(Contract):
    rate_table: list[list[float]] = Field(default_factory=list, max_length=64)

    @model_serializer(mode="wrap")
    def portable(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for key in ["rate_table"]:
            if not data.get(key):
                data.pop(key, None)
        return data

    frequency_mhz: Positive
    tx_dbm: float
    tx_gain_dbi: float
    rx_gain_dbi: float
    loss_db: Nonnegative
    threshold_dbm: float
    rate_mbps: Positive
    pattern: list[list[float]] = Field(default_factory=list, max_length=181)

    @model_validator(mode="after")
    def curve(self) -> Self:
        check_curve(self.rate_table)
        if self.rate_table and (
            self.rate_table[0][0] != 0
            or any(rate <= 0 or rate > self.rate_mbps for _, rate in self.rate_table)
        ):
            raise ValueError(
                "Start margin table at 0 dB with positive rates up to the nominal rate"
            )
        check_curve(self.pattern, 180)
        return self


class Instrument(Contract):
    min_range_km: Nonnegative = 0
    max_range_km: Positive | None = None
    tracking_deg_s: Positive | None = None
    dwell_s: Nonnegative = 0
    cooldown_s: Nonnegative = 0
    duty_percent: float = Field(default=100, gt=0, le=100)
    active_w: Nonnegative = 0
    data_mbps: Nonnegative = 0
    optics: Optics | None = None
    radio: Radio | None = None
    available: list[Interval] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def limits(self) -> Self:
        if self.max_range_km and self.min_range_km >= self.max_range_km:
            raise ValueError("Maximum range must exceed minimum")
        if self.radio and (self.optics or self.data_mbps):
            raise ValueError("Use separate sensors for acquisition and transfer")
        return self


class Request(Contract):
    sensor: Name
    target: Name
    duration_s: Positive
    priority: int = 1
    earliest: UtcTime | None = None
    deadline: UtcTime | None = None
    locked_start: UtcTime | None = None
    transfer_via: Name | None = None
    receiver: Name | None = None
    interruption: Literal["resume", "continuous"] | None = None

    @model_validator(mode="after")
    def valid(self) -> Self:
        if any([self.transfer_via, self.receiver, self.interruption]) and not all(
            [self.transfer_via, self.receiver, self.interruption, self.deadline]
        ):
            raise ValueError("Delivery needs radio, receiver, deadline and interruption policy")
        return self


class Engineering(Contract):
    platforms: dict[Name, PlatformProfile] = Field(default_factory=dict)
    sensors: dict[Name, Instrument] = Field(default_factory=dict)
    requests: dict[Name, Request] = Field(default_factory=dict, max_length=100)


class Scenario(Contract):
    scenario_version: Literal["1", "2", "3", "4"]
    model_version: Literal["1", "2", "3", "4"]
    engineering: Engineering | None = None
    name: Label
    interval: Interval
    facilities: dict[Name, Facility]
    satellites: dict[Name, ConstellationMember | Satellite]
    sensors: dict[Name, Sensor]
    analyses: dict[Name, Analysis]
    sources: dict[Name, SourceObject] = Field(default_factory=dict)
    earth_orientation: EarthOrientation | None = None

    @model_serializer(mode="wrap")
    def portable(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.engineering is None:
            data.pop("engineering", None)
        return data

    @model_validator(mode="after")
    def references(self) -> Self:
        platforms = self.facilities.keys() | self.satellites.keys()
        ids = [*self.facilities, *self.satellites, *self.sensors, *self.analyses]
        if len(set(ids)) != len(ids):
            raise ValueError("Object IDs must be unique across the scenario")
        advanced = self.scenario_version in ("3", "4")
        if (
            (self.scenario_version == "4") != (self.model_version == "4")
            or advanced != (self.model_version in ("3", "4"))
            or advanced != (self.engineering is not None)
        ):
            raise ValueError(
                "Engineering inputs require scenario format 3 and observation model 3 together"
            )
        v4 = self.model_version == "4"
        if not v4 and any(
            isinstance(s.orbit, Orbit) and s.orbit.propagator for s in self.satellites.values()
        ):
            raise ValueError("J2 propagation requires model 4")
        if self.engineering:
            e = self.engineering
            for inst in e.sensors.values():
                if inst.optics and inst.optics.max_ground_m and not inst.optics.ground_projection:
                    raise ValueError("Enable ground projection for a ground sample limit")
                if not v4 and (
                    (inst.radio and inst.radio.rate_table)
                    or (inst.optics and inst.optics.ground_projection)
                ):
                    raise ValueError("Variable rate and projected imaging require model 4")
            for key, profile in e.platforms.items():
                if (
                    profile.power
                    and profile.power.eclipse
                    and (
                        not v4
                        or key not in self.satellites
                        or profile.power.generation_profile
                        or self.earth_orientation
                    )
                ):
                    raise ValueError(
                        "Eclipse generation requires model 4 spacecraft, installed Earth orientation and no generation profile"
                    )
            if not e.platforms.keys() <= platforms or not e.sensors.keys() <= self.sensors.keys():
                raise ValueError("Unknown engineering platform or sensor")
            for pid, p in e.platforms.items():
                if (
                    pid in self.satellites
                    and (p.route or p.horizon or p.kind not in (None, "spacecraft"))
                    or pid in self.facilities
                    and p.kind == "spacecraft"
                ):
                    raise ValueError("Profile incompatible with platform")
                for rows in (p.route, p.attitude):
                    stamps = [datetime.fromisoformat(r.time) for r in rows]
                    if stamps and (
                        any(a >= b for a, b in zip(stamps, stamps[1:], strict=False))
                        or stamps[0] > datetime.fromisoformat(self.interval.start)
                        or stamps[-1] < datetime.fromisoformat(self.interval.end)
                    ):
                        raise ValueError(
                            "Timed profiles must increase strictly and cover the whole scenario"
                        )
            for req in e.requests.values():
                if req.sensor not in self.sensors or req.target not in platforms:
                    raise ValueError("Unknown request sensor or target")
                if req.transfer_via and (
                    req.transfer_via not in self.sensors
                    or req.receiver not in platforms
                    or self.sensors[req.transfer_via].platform != self.sensors[req.sensor].platform
                    or not e.sensors.get(req.transfer_via, Instrument()).radio
                ):
                    raise ValueError("Use a radio on the collecting platform and a valid receiver")
        if self.sources and self.scenario_version == "1":
            raise ValueError("STK inventory requires scenario version 2")
        if self.scenario_version == "1" and (
            self.earth_orientation
            or any(isinstance(s, ConstellationMember) for s in self.satellites.values())
            or any(not isinstance(s.orbit, Orbit) for s in self.satellites.values())
            or any(s.mount.rectangle or s.target for s in self.sensors.values())
            or any(f.role != "Facility" for f in self.facilities.values())
        ):
            raise ValueError(
                "Set scenario_version to 2 for this constellation, trajectory, ground role, mount or Earth orientation"
            )
        for key, sensor in self.sensors.items():
            if sensor.platform not in platforms:
                raise ValueError(f"Sensor {key} has an unknown parent")
            if sensor.target is not None and (
                sensor.mount.mode != "tracking"
                or sensor.target not in platforms
                or sensor.target == sensor.platform
                or (
                    not advanced
                    and (sensor.platform in self.facilities) == (sensor.target in self.facilities)
                )
            ):
                raise ValueError(f"Sensor {key} requires a compatible tracking target")
        for key, analysis in self.analyses.items():
            source_sensors = {i for i, s in self.sources.items() if s.kind == "Sensor"}
            source_platforms = {
                i
                for i, s in self.sources.items()
                if s.kind in {"Satellite", "Facility", "Target", "Place", "Ephemeris"}
            }
            for values, allowed in (
                (analysis.sensors, self.sensors.keys() | source_sensors),
                (analysis.targets, platforms | source_platforms),
            ):
                if len(set(values)) != len(values) or not set(values) <= allowed:
                    raise ValueError(f"Analysis {key} has duplicate or unknown selections")
        return self

    def pairs(self, analysis: Analysis) -> Iterator[tuple[str, str]]:
        sites = [target for target in analysis.targets if target in self.facilities]
        satellites = [target for target in analysis.targets if target in self.satellites]
        for sensor in analysis.sensors:
            targets = satellites if self.sensors[sensor].platform in self.facilities else sites
            if self.engineering:
                targets = [t for t in analysis.targets if t != self.sensors[sensor].platform]
            for target in targets:
                if self.sensors[sensor].target in {None, target}:
                    yield sensor, target
