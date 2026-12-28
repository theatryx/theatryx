"""Sampled geometric visibility and sample statistics for a civilian downlink study."""

import math
from collections.abc import Iterable
from datetime import datetime
from itertools import pairwise
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, Field, model_validator

from .contracts import Capability, Contract, NoParameters, Registry

# EPSG ellipsoid 7030. Coordinates and the local tangent basis follow ESA Navipedia.
A_M = 6378137.0
FLATTENING = 1.0 / 298.257223563
E2 = FLATTENING * (2.0 - FLATTENING)


def _calendar_time(value: str) -> str:
    datetime.fromisoformat(value)
    return value


UtcTime = Annotated[
    str,
    Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$"),
    AfterValidator(_calendar_time),
]
Elevation = Annotated[float, Field(ge=-90, le=90)]
Mask = Annotated[float, Field(ge=0, le=90)]


class Station(Contract):
    """WGS 84 geodetic latitude north, longitude east, and ellipsoidal height."""

    frame: Literal["EPSG:4979"]
    latitude_deg: Elevation
    longitude_deg: float = Field(ge=-180, le=180)
    ellipsoid_height_m: float = Field(ge=0)


class Position(Contract):
    time: UtcTime
    x: float
    y: float
    z: float


def _check_time_order(tags: Iterable[str]) -> None:
    instants = (datetime.fromisoformat(tag) for tag in tags)
    if any(later <= earlier for earlier, later in pairwise(instants)):
        raise ValueError("Sample times must be strictly increasing")


class Track(Contract):
    frame: Literal["EPSG:4978"]
    position_unit: Literal["m"]
    time_system: Literal["UTC"]
    samples: list[Position] = Field(min_length=1)

    @model_validator(mode="after")
    def increasing_times(self) -> Self:
        _check_time_order(sample.time for sample in self.samples)
        return self


class GeometryInputs(Contract):
    station: Station
    track: Track


class GeometryParameters(Contract):
    minimum_elevation_deg: Mask


class Observation(Contract):
    time: UtcTime
    elevation_deg: Elevation
    visible: bool


class Visibility(Contract):
    frame: Literal["WGS84 station ENU"]
    angle_unit: Literal["deg"]
    time_system: Literal["UTC"]
    minimum_elevation_deg: Mask
    samples: list[Observation] = Field(min_length=1)

    @model_validator(mode="after")
    def consistent_samples(self) -> Self:
        _check_time_order(sample.time for sample in self.samples)
        if any(
            sample.visible != (sample.elevation_deg >= self.minimum_elevation_deg)
            for sample in self.samples
        ):
            raise ValueError("Visibility flags must agree with the inclusive elevation mask")
        return self


def _sincos(angle_deg: float) -> tuple[float, float]:
    # Preserve exact axis alignments at geographic poles and cardinal meridians.
    if angle_deg % 90 == 0:
        return ((0, 1), (1, 0), (0, -1), (-1, 0))[int(angle_deg / 90) % 4]
    angle = math.radians(angle_deg)
    return math.sin(angle), math.cos(angle)


def sampled_visibility(inputs: GeometryInputs, parameters: GeometryParameters) -> Visibility:
    station = inputs.station
    sin_lat, cos_lat = _sincos(station.latitude_deg)
    sin_lon, cos_lon = _sincos(station.longitude_deg)
    prime_vertical = A_M / math.sqrt(1.0 - E2 * sin_lat**2)
    radius = (prime_vertical + station.ellipsoid_height_m) * cos_lat
    x0, y0 = radius * cos_lon, radius * sin_lon
    z0 = (prime_vertical * (1.0 - E2) + station.ellipsoid_height_m) * sin_lat

    samples = []
    for point in inputs.track.samples:
        dx, dy, dz = point.x - x0, point.y - y0, point.z - z0
        if dx == dy == dz == 0:
            raise ValueError(f"Elevation undefined at a coincident position at {point.time}")
        radial_xy = cos_lon * dx + sin_lon * dy
        east = -sin_lon * dx + cos_lon * dy
        north = cos_lat * dz - sin_lat * radial_xy
        up = cos_lat * radial_xy + sin_lat * dz
        horizontal = math.hypot(east, north)
        if not math.isfinite(horizontal) or not math.isfinite(up):
            raise ValueError(f"Coordinate arithmetic exceeded finite range at {point.time}")
        elevation = math.degrees(math.atan2(up, horizontal))
        samples.append(
            Observation(
                time=point.time,
                elevation_deg=elevation,
                visible=elevation >= parameters.minimum_elevation_deg,
            )
        )
    return Visibility(
        frame="WGS84 station ENU",
        angle_unit="deg",
        time_system="UTC",
        minimum_elevation_deg=parameters.minimum_elevation_deg,
        samples=samples,
    )


class SummaryInputs(Contract):
    visibility: Visibility


class SampleSummary(Contract):
    total_samples: int = Field(gt=0)
    visible_samples: int = Field(ge=0)
    visible_sample_fraction: float = Field(ge=0, le=1)
    fraction_unit: Literal["1"]


def summarize(inputs: SummaryInputs, parameters: NoParameters) -> SampleSummary:
    samples = inputs.visibility.samples
    count = sum(sample.visible for sample in samples)
    return SampleSummary(
        total_samples=len(samples),
        visible_samples=count,
        visible_sample_fraction=count / len(samples),
        fraction_unit="1",
    )


GEOMETRY = Capability(
    id="geometry.visibility",
    version="0.0.1",
    license_expression="Apache-2.0",
    description="Elevation above the local tangent plane and inclusive mask at each supplied instant.",
    inputs=GeometryInputs,
    parameters=GeometryParameters,
    output=Visibility,
    execute=sampled_visibility,
    assumptions=(
        "Station fixed on or above the WGS 84 ellipsoid. Positions supplied in the same terrestrial realization.",
        "Ideal straight line of sight. The local up vector is the ellipsoid normal.",
    ),
    limitations=(
        "Sample instants only. Omits terrain, atmosphere, RF performance, propagation and continuous events.",
    ),
    verification=("docs/VALIDATION.md#sampled-elevation", "tests/test_geometry.py"),
)
SUMMARY = Capability(
    id="visibility.summary",
    version="0.0.1",
    license_expression="Apache-2.0",
    description="Count equally weighted visible samples.",
    inputs=SummaryInputs,
    parameters=NoParameters,
    output=SampleSummary,
    execute=summarize,
    assumptions=("Each supplied observation receives equal weight.",),
    limitations=(
        "Irregular sampling can bias the fraction. No time weighting or access duration.",
    ),
    verification=("docs/VALIDATION.md#sample-statistics", "tests/test_geometry.py"),
)


def builtin_registry() -> Registry:
    registry = Registry()
    registry.register(GEOMETRY)
    registry.register(SUMMARY)
    return registry
