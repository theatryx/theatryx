"""Independent optical sampling and free-space link calculations."""

from typing import Self

import numpy as np
from astropy.constants import c
from pydantic import Field, model_validator

from ..contracts import Capability, Contract, NoParameters
from .models import Nonnegative, Optics, Radio
from .science import Vector


class RaySet(Contract):
    range_m: list[Nonnegative] = Field(min_length=1)
    rate_rad_s: list[Nonnegative]
    off_axis_deg: list[Nonnegative]

    @model_validator(mode="after")
    def aligned(self) -> Self:
        if not len(self.range_m) == len(self.rate_rad_s) == len(self.off_axis_deg):
            raise ValueError("Supply matching range, rate and pointing arrays")
        if min(self.range_m) <= 0 or max(self.off_axis_deg) > 180:
            raise ValueError("Use positive distances and angles up to 180 degrees")
        return self


class ImagingInputs(Contract):
    rays: RaySet
    camera: Optics


class Image(Contract):
    sample_m: list[float]
    width_m: list[float]
    height_m: list[float]
    uncompensated_smear_px: list[float]


class LinkInputs(Contract):
    rays: RaySet
    radio: Radio


class Link(Contract):
    received_dbm: list[float]
    link_margin_db: list[float]


def optical_values(camera: Optics, dist: Vector, rate: Vector) -> dict[str, Vector]:
    pitch = camera.pixel_um / 1000 / camera.focal_mm
    return {
        "sample_m": dist * pitch,
        "width_m": dist * pitch * camera.width_px,
        "height_m": dist * pitch * camera.height_px,
        "uncompensated_smear_px": rate * camera.exposure_ms / 1000 / pitch,
    }


def radio_values(radio: Radio, dist: Vector, angle: Vector) -> dict[str, Vector]:
    loss = 20 * np.log10(4 * np.pi * dist * radio.frequency_mhz * 1.0e6 / c.value)
    if radio.pattern:
        pattern = np.asarray(radio.pattern)
        loss += np.interp(angle, pattern[:, 0], pattern[:, 1])
    received = radio.tx_dbm + radio.tx_gain_dbi + radio.rx_gain_dbi - radio.loss_db - loss
    return {"received_dbm": received, "link_margin_db": received - radio.threshold_dbm}


def imaging(i: ImagingInputs, _: NoParameters) -> Image:
    metrics = optical_values(i.camera, np.asarray(i.rays.range_m), np.asarray(i.rays.rate_rad_s))
    return Image.model_validate({k: v.tolist() for k, v in metrics.items()})


def link(i: LinkInputs, _: NoParameters) -> Link:
    metrics = radio_values(i.radio, np.asarray(i.rays.range_m), np.asarray(i.rays.off_axis_deg))
    return Link.model_validate({k: v.tolist() for k, v in metrics.items()})


OPTICS = Capability(
    "studio.optics",
    "1",
    "Normal-plane detector sampling",
    ImagingInputs,
    NoParameters,
    Image,
    imaging,
    ("Pinhole camera. Square pixels and constant apparent angular rate during exposure.",),
    ("No terrain projection, distortion or compensation.",),
    ("docs/STUDIES.md", "tests/test_operations.py"),
    dependencies=("numpy",),
    license_expression="Apache-2.0",
)
RADIO = Capability(
    "studio.radio",
    "1",
    "Free space link margin",
    LinkInputs,
    NoParameters,
    Link,
    link,
    ("Constant terminal gains plus supplied off-axis attenuation.",),
    ("No implicit propagation or interference losses.",),
    ("docs/STUDIES.md", "tests/test_operations.py"),
    dependencies=("numpy", "astropy"),
    license_expression="Apache-2.0",
)
