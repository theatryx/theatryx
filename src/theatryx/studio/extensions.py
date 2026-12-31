"""Explicit, process-local post-delivery extensions. No discovery from study data."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from importlib import metadata
from importlib.util import find_spec
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import Field, JsonValue, model_validator

from .. import Capability, Contract, Mission, Registry, run
from ..engine import _hash
from ..mission import Step
from ..packages import UtcTime
from .models import Scenario

Row = dict[str, Any]
GROUP = "theatryx.post_delivery.v1"


class DeliveryEvidence(Contract):
    """One planned request. Decimal MB, UTC, no spatial frame."""

    version: Literal["1"] = "1"
    request: str
    platform: str
    receiver: str
    collected_mb: float = Field(ge=0)
    delivered_mb: float = Field(ge=0)
    acquisition_start: UtcTime | None
    acquisition_end: UtcTime | None
    completion_utc: UtcTime | None
    deadline: UtcTime
    complete: bool
    reason: str


class DeliveryInputs(Contract):
    delivery: DeliveryEvidence


class Identity(Contract):
    interface: Literal["1"] = "1"
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,59}$")
    version: str = Field(min_length=1)
    distribution: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    distribution_version: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    dependencies: dict[str, str]


class Selection(Contract):
    identity: Identity
    parameters: dict[str, JsonValue]


class ModelResult(Contract):
    selection: Selection
    declaration: Row
    rows: list[Row]
    inputs: list[DeliveryEvidence]
    input_hashes: list[str]
    environment: Row

    @model_validator(mode="after")
    def consistent(self) -> Self:
        pin = self.selection.identity
        if self.declaration.get("id") != pin.id or self.declaration.get("version") != pin.version:
            raise ValueError("Model declaration disagrees with selection")
        if (
            not self.inputs
            or len(self.inputs) != len(self.rows)
            or len(self.input_hashes) != len(self.inputs)
        ):
            raise ValueError("Missing model request evidence")
        props = schema_fields(self.declaration["output"], parameters=False)
        for evidence, row, digest in zip(self.inputs, self.rows, self.input_hashes, strict=True):
            data = evidence.model_dump(mode="json")
            if (
                _hash(data) != digest
                or set(row) != set(data) | set(props)
                or any(row[k] != v for k, v in data.items())
            ):
                raise ValueError("Inconsistent post-delivery evidence")
        return self


def normalized(name: str) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9]+(?:[-_.]+[a-zA-Z0-9]+)*", name):
        raise ValueError("Supply an installed distribution name, not a path or import")
    return re.sub(r"[-_.]+", "-", name.lower())


def schema_fields(schema: Row, *, parameters: bool) -> Row:
    """Support scalar fields only. Units are supplied by the author."""
    props: Row = schema["properties"]
    for name, spec in props.items():
        if not re.fullmatch("[a-z][a-z0-9_]*", name) or name in {"constructor", "prototype"}:
            raise ValueError(f"Unsupported field name: {name}")
        if not parameters and name in DeliveryEvidence.model_fields:
            raise ValueError(f"Reserved delivery field: {name}")
        types = spec.get("anyOf", [spec])
        kinds = [t.get("type") for t in types if t.get("type") != "null"]
        if len(kinds) != 1 or kinds[0] not in ("integer", "number", "boolean", "string"):
            raise ValueError(f"Unsupported scalar field: {name}")
        if parameters and (
            len(types) != 1
            or (kinds[0] == "string" and not ("enum" in spec or spec.get("maxLength")))
        ):
            raise ValueError(f"Supply a required scalar, bounded text or enum: {name}")
        if kinds[0] in ("integer", "number") and not spec.get("unit"):
            raise ValueError(f"Declare a unit for {name}, including 1 for unitless values")
    return props


class ModelRegistry:
    """A trusted host registers reviewed capabilities once before serving studies."""

    def __init__(self) -> None:
        self.registry = Registry()
        self.identities: dict[str, Identity] = {}

    def register(
        self,
        model: Capability[Any, Any, Any],
        distribution: str,
        distribution_version: str,
        sha256: str,
    ) -> None:
        from . import studio_registry

        if model.inputs is not DeliveryInputs or model.id in studio_registry("3").list():
            raise ValueError("Use DeliveryInputs and a unique external model identifier")
        declaration = model.describe()
        schema_fields(declaration["parameters"], parameters=True)
        if not schema_fields(declaration["output"], parameters=False):
            raise ValueError("Declare at least one model output")
        identity = Identity(
            id=model.id,
            version=model.version,
            distribution=normalized(distribution),
            distribution_version=distribution_version,
            sha256=sha256,
            dependencies={d: metadata.version(d) for d in model.dependencies},
        )
        self.registry.register(model)
        self.identities[model.id] = identity

    def catalog(self) -> list[Row]:
        return [
            dict(identity=self.identities[k].model_dump(), **self.registry.get(k).describe())
            for k in self.registry.list()
        ]

    def select(self, model_id: str, parameters: Row) -> Selection:
        model = self.registry.get(model_id)
        values = model.parameters.model_validate(parameters)
        return Selection(
            identity=self.identities[model_id], parameters=values.model_dump(mode="json")
        )

    def check(self, selections: list[Selection]) -> None:
        for selection in selections:
            pin = selection.identity
            if pin.id not in self.identities:
                raise ValueError(
                    f"{pin.id} is disabled. Restart with --enable-model {pin.distribution}"
                )
            if self.identities[pin.id] != pin:
                raise ValueError(
                    f"Changed identity for {pin.id}. Restore the recorded build or select a new revision."
                )
            if self.select(pin.id, selection.parameters) != selection:
                raise ValueError(f"Save all resolved parameters for {pin.id}")


def implementation_hash(dist: metadata.Distribution) -> str:
    """Hash installed code and resources in stable distribution-relative order."""
    digest = hashlib.sha256()
    paths = [
        f
        for f in dist.files or ()
        if f.parts
        and f.parts[0] != ".."
        and not f.parts[0].endswith(".dist-info")
        and f.suffix != ".pyc"
        and "__pycache__" not in f.parts
    ]
    if not paths or any("__editable__" in str(f) for f in paths):
        raise ValueError("Install a built model wheel with a file inventory")
    for f in sorted(paths, key=str):
        digest.update(str(f).encode() + b"\0" + hashlib.sha256(f.read_binary()).digest())
    for key in ("entry_points.txt", "METADATA"):
        digest.update((dist.read_text(key) or "").encode())
    return digest.hexdigest()


def load_models(names: list[str]) -> ModelRegistry:
    """Only host-supplied names may reach this function. Loading runs trusted Python."""
    registry = ModelRegistry()
    for name in names:
        key = normalized(name)
        try:
            matches = list(metadata.distributions(name=key))
            if len(matches) != 1:
                raise ValueError("Expected one installed distribution")
            dist = matches[0]
            entries = [ep for ep in dist.entry_points if ep.group == GROUP]
            if len(entries) != 1 or normalized(dist.metadata["Name"]) != key:
                raise ValueError(f"Expected one {GROUP} entry point")
            from packaging.requirements import Requirement

            requires = [Requirement(r) for r in dist.requires or ()]
            core = [
                r
                for r in requires
                if normalized(r.name) == "theatryx" and (not r.marker or r.marker.evaluate())
            ]
            if not core or not all(
                str(r.specifier) and metadata.version("theatryx") in r.specifier for r in core
            ):
                raise ValueError("Missing or incompatible Theatryx requirement")
            digest = implementation_hash(dist)
            # Do not attribute a shadowing module to the approved wheel.
            top = entries[0].module.split(".")[0]
            spec = find_spec(top)
            if (
                not spec
                or not spec.origin
                or not any(
                    Path(f.locate()).resolve() == Path(spec.origin).resolve()
                    for f in dist.files or ()
                    if f.parts[0] in (top, top + ".py")
                )
            ):
                raise ValueError("Model module is outside the installed distribution")
            model = entries[0].load()
            if not isinstance(model, Capability) or model.id != entries[0].name:
                raise ValueError("Entry point must match the declared capability ID")
            registry.register(model, key, dist.version, digest)
        except Exception as exc:
            raise ValueError(f"Cannot enable {key}: {exc}") from exc
    return registry


def delivery_inputs(s: Scenario, schedule: Row) -> list[DeliveryEvidence]:
    if not s.engineering:
        return []
    tasks = {t["request"]: t for t in schedule.get("tasks", []) if not t["transfer"]}
    evidence = []
    for k, r in s.engineering.requests.items():
        if not (r.transfer_via and r.receiver and r.deadline):
            continue
        task = tasks.get(k, {})
        item = schedule.get("deliveries", {}).get(k, {})
        evidence.append(
            DeliveryEvidence(
                request=k,
                platform=s.sensors[r.sensor].platform,
                receiver=r.receiver,
                deadline=r.deadline,
                acquisition_start=task.get("start"),
                acquisition_end=task.get("stop"),
                collected_mb=task.get("mb", 0),
                delivered_mb=item.get("delivered_mb", 0),
                completion_utc=item.get("completion_utc"),
                complete=item.get("complete", False),
                reason=item.get("reason")
                or schedule.get("rejected", {}).get(k, "" if item else "No delivery evidence"),
            )
        )
    return evidence


def calculate(
    registry: ModelRegistry,
    selections: list[Selection],
    s: Scenario,
    schedule: Row,
    cancel: Callable[[], bool],
    progress: Callable[[Row], None],
) -> dict[str, ModelResult]:
    if not selections:
        return {}
    inputs = delivery_inputs(s, schedule)
    results = {}
    for selection in selections:
        pin = selection.identity
        declaration = registry.registry.get(pin.id).describe()
        rows = []
        hashes = []
        env: Row = {}
        for i, evidence in enumerate(inputs):
            if cancel():
                raise ValueError("Study cancelled")
            progress(dict(phase="Model " + pin.id, completed=i, total=len(inputs)))
            mission = Mission(
                schema_version="1",
                id="post_delivery",
                description="Post-delivery analysis",
                inputs={"delivery": evidence.model_dump(mode="json")},
                steps={
                    "model": Step(
                        package=pin.id,
                        version=pin.version,
                        inputs={"delivery": "inputs.delivery"},
                        parameters=selection.parameters,
                    )
                },
            )
            result = run(mission, registry.registry)
            hashes.append(result["input_sha256"]["delivery"])
            env = result["environment"]
            output = result["steps"]["model"]["output"]
            rows.append({**evidence.model_dump(), **output})
        if cancel():
            raise ValueError("Study cancelled")
        progress(dict(phase="Model " + pin.id, completed=len(inputs), total=len(inputs)))
        results["model." + pin.id] = ModelResult(
            selection=selection,
            declaration=declaration,
            inputs=inputs,
            input_hashes=hashes,
            environment=env,
            rows=rows,
        )
    return results
