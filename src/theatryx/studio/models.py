"""Portable authoring document and named scientific inputs for Studio v1."""

from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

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


class Scenario(Contract):
    scenario_version: Literal["1", "2"]
    model_version: Literal["1", "2"]
    name: Label
    interval: Interval
    facilities: dict[Name, Facility]
    satellites: dict[Name, ConstellationMember | Satellite]
    sensors: dict[Name, Sensor]
    analyses: dict[Name, Analysis]
    sources: dict[Name, SourceObject] = Field(default_factory=dict)
    earth_orientation: EarthOrientation | None = None

    @model_validator(mode="after")
    def references(self) -> Self:
        platforms = self.facilities.keys() | self.satellites.keys()
        ids = [*self.facilities, *self.satellites, *self.sensors, *self.analyses]
        if len(set(ids)) != len(ids):
            raise ValueError("Object IDs must be unique across the scenario")
        if self.sources and self.scenario_version != "2":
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
                or (sensor.platform in self.facilities) == (sensor.target in self.facilities)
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
            for target in targets:
                if self.sensors[sensor].target in {None, target}:
                    yield sensor, target
