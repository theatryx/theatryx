"""Constant post-reception delay. This example does not schedule a ground processor."""

from datetime import datetime, timedelta

from pydantic import Field

from theatryx import Capability, Contract
from theatryx.studio.extensions import DeliveryInputs


class Processing(Contract):
    processing_s: float = Field(
        default=300,
        ge=0,
        le=86400,
        title="Ground processing delay",
        description="Elapsed time after complete delivery.",
        json_schema_extra={"unit": "s"},
    )


class Product(Contract):
    processing_s: float = Field(json_schema_extra={"unit": "s"})
    processing_start: str | None = Field(json_schema_extra={"unit": "UTC"})
    ready_utc: str | None = Field(json_schema_extra={"unit": "UTC"})
    margin_s: float | None = Field(
        json_schema_extra={"unit": "s", "minimum_check": 0, "title": "Ready by deadline"}
    )
    ready: bool | None


def process(inputs: DeliveryInputs, parameters: Processing) -> Product:
    d = inputs.delivery
    delay = parameters.processing_s
    if (
        not d.complete
        or not d.completion_utc
        or d.collected_mb <= 0
        or d.delivered_mb + 1e-8 < d.collected_mb
    ):
        return Product(
            processing_s=delay, processing_start=None, ready_utc=None, margin_s=None, ready=None
        )
    finish = datetime.fromisoformat(d.completion_utc) + timedelta(seconds=delay)
    margin = (datetime.fromisoformat(d.deadline) - finish).total_seconds()
    return Product(
        processing_s=delay,
        processing_start=d.completion_utc,
        ready_utc=finish.isoformat().replace("+00:00", "Z"),
        margin_s=margin,
        ready=margin >= 0,
    )


model = Capability(
    "processing",
    "1",
    "Ground processing",
    DeliveryInputs,
    Processing,
    Product,
    process,
    ("Each complete reception starts processing immediately. Deadline is inclusive in UTC.",),
    (
        "Synthetic constant delay. No queueing, shared resources or measured uncertainty. Microsecond precision.",
    ),
    ("examples/processing/test_processing.py",),
    license_expression="Apache-2.0",
)
