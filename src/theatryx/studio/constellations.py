"""Circular Walker design elements at one common UTC epoch."""

from typing import Literal, Self

from pydantic import Field, model_validator

from ..contracts import Capability, Contract, NoParameters
from ..packages import A_M, UtcTime
from .models import MAX_SCENE_SATELLITES, Orbit


class WalkerDesign(Contract):
    pattern: Literal["delta", "star"]
    planes: int = Field(ge=1, le=MAX_SCENE_SATELLITES)
    satellites_per_plane: int = Field(ge=1, le=MAX_SCENE_SATELLITES)
    phasing: int = Field(ge=0)
    altitude_km: float = Field(gt=0)
    inclination_deg: float = Field(ge=0, le=180)
    epoch: UtcTime
    ascending_node_deg: float = Field(ge=0, lt=360)
    argument_of_latitude_deg: float = Field(ge=0, lt=360)

    @property
    def count(self) -> int:
        return self.planes * self.satellites_per_plane

    @model_validator(mode="after")
    def layout(self) -> Self:
        if self.phasing >= self.planes:
            raise ValueError("Phasing must be smaller than the number of planes")
        if self.count > MAX_SCENE_SATELLITES:
            raise ValueError(f"A layout can contain up to {MAX_SCENE_SATELLITES} satellites")
        return self


class WalkerInputs(Contract):
    design: WalkerDesign


class WalkerLayout(Contract):
    planes: list[list[Orbit]]


def layout(inputs: WalkerInputs, _: NoParameters) -> WalkerLayout:
    design = inputs.design
    spread = 360 if design.pattern == "delta" else 180
    planes = []
    for p in range(design.planes):
        node = (design.ascending_node_deg + p * spread / design.planes) % 360
        phase = design.argument_of_latitude_deg + p * design.phasing * 360 / design.count
        planes.append(
            [
                Orbit(
                    frame="GCRS",
                    epoch=design.epoch,
                    semimajor_axis_km=A_M / 1000 + design.altitude_km,
                    eccentricity=0,
                    inclination_deg=design.inclination_deg,
                    ascending_node_deg=node,
                    argument_of_periapsis_deg=0,
                    mean_anomaly_deg=(phase + s * 360 / design.satellites_per_plane) % 360,
                )
                for s in range(design.satellites_per_plane)
            ]
        )
    return WalkerLayout(planes=planes)


WALKER = Capability(
    "studio.walker_layout",
    "1",
    "Circular Walker Delta or Star design elements in GCRS",
    WalkerInputs,
    NoParameters,
    WalkerLayout,
    layout,
    (
        "Altitude in km above the WGS 84 equatorial radius. All angles in degrees at a common UTC epoch.",
        "Zero eccentricity and argument of periapsis. Positive interplane phasing advances argument of latitude.",
    ),
    ("Ideal initial elements. Propagation and conjunction assessment are separate calculations.",),
    ("docs/STUDIO.md#satellite-constellations", "tests/test_studio_constellations.py"),
    license_expression="Apache-2.0",
)
