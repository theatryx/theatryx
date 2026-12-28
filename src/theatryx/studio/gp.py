"""Validated CelesTrak GP snapshots. Catalog identity is independent of SGP4 dynamics."""

from datetime import datetime
from typing import Annotated, Any, Literal, Self

from pydantic import Field, model_validator

from ..contracts import Contract
from ..packages import UtcTime

Number = Annotated[float, Field(strict=False)]
Angle = Annotated[float, Field(ge=0, lt=360, strict=False)]


class GPElements(Contract):
    NORAD_CAT_ID: int = Field(ge=1, le=999999999, strict=False)
    EPOCH: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z?$")
    MEAN_MOTION: float = Field(gt=0, strict=False)
    ECCENTRICITY: float = Field(ge=0, lt=1, strict=False)
    INCLINATION: float = Field(ge=0, le=180, strict=False)
    RA_OF_ASC_NODE: Angle
    ARG_OF_PERICENTER: Angle
    MEAN_ANOMALY: Angle
    BSTAR: Number
    MEAN_MOTION_DOT: Number
    MEAN_MOTION_DDOT: Number
    CENTER_NAME: Literal["EARTH"] = "EARTH"
    REF_FRAME: Literal["TEME"] = "TEME"
    TIME_SYSTEM: Literal["UTC"] = "UTC"
    MEAN_ELEMENT_THEORY: Literal["SGP4"] = "SGP4"

    @model_validator(mode="after")
    def epoch_valid(self) -> Self:
        datetime.fromisoformat(self.EPOCH.removesuffix("Z"))
        return self


class GPOrbit(Contract):
    source: Literal["CelesTrak GP", "SatNOGS DB TLE"]
    retrieved: UtcTime
    query: str
    record: dict[str, str | int | float | None]

    @property
    def elements(self) -> GPElements:
        return GPElements.model_validate(
            {k: v for k, v in self.record.items() if k in GPElements.model_fields}
        )

    @model_validator(mode="after")
    def validated(self) -> Self:
        _ = self.elements
        return self

    def propagator(self) -> Any:
        from sgp4 import omm
        from sgp4.api import WGS72, Satrec

        fields = self.elements.model_dump()
        # sgp4 2.25 restricts its bookkeeping identifier to Alpha-5. The identifier
        # has no role in the dynamics. The original NORAD ID stays in the snapshot.
        fields["NORAD_CAT_ID"] = 0
        fields["EPOCH"] = datetime.fromisoformat(fields["EPOCH"].removesuffix("Z")).isoformat(
            timespec="microseconds"
        )
        fields.update(
            CLASSIFICATION_TYPE="U",
            OBJECT_ID="",
            EPHEMERIS_TYPE=0,
            ELEMENT_SET_NO=0,
            REV_AT_EPOCH=0,
        )
        satellite = Satrec()
        omm.initialize(satellite, fields, WGS72)
        return satellite
