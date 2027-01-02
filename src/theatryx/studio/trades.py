"""Version 3 trade definitions and compact results. Each trial is an ordinary v1/v2 study."""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import random
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from ..contracts import Contract
from ..errors import MissionError
from .decisions import Study, StudyResult, estimate_study, run_study
from .execution import Cancel, Cancelled, Detail, Progress, never, silent
from .extensions import ModelRegistry
from .providers import Row, number, unit
from .variants import Variable, resolve
from .verification import convergence_rows


def digest(data: object) -> str:
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    ).hexdigest()


class Axis(Contract):
    name: str = Field(min_length=1, max_length=80)
    paths: list[str] = Field(min_length=1, max_length=256)
    unit: str = Field(min_length=1, max_length=40)
    values: list[float] = Field(min_length=1, max_length=100)


class Uncertainty(Variable):
    unit: str = Field(min_length=1, max_length=40)
    source: str = Field(min_length=1, max_length=500)
    applicability: str = Field(min_length=1, max_length=500)
    illustrative: bool


class TradeStudy(Contract):
    """A bounded grid over named comparable architectures. Axes set absolute values."""

    version: Literal["3"] = "3"
    generator_version: Literal["1"] = "1"
    base: Study
    axes: list[Axis] = Field(default_factory=list, max_length=30)
    uncertainty: list[Uncertainty] = Field(default_factory=list, max_length=30)
    count: int = Field(default=1, ge=1, le=100)
    seed: int = 42
    compliance_pct: float = Field(default=100.0, gt=0, le=100)
    goals: dict[str, Literal["min", "max"]] = Field(min_length=1, max_length=10)
    detail: Detail = "summary"

    @model_validator(mode="after")
    def validate_grid(self) -> Self:
        if self.base.sweep or not any(r.mandatory for r in self.base.requirements):
            raise ValueError("Use a study with mandatory requirements and no nested campaign")
        if not self.uncertainty and self.count != 1:
            raise ValueError("Multiple draws need an uncertainty definition")
        if any(not u.source.strip() or not u.applicability.strip() for u in self.uncertainty):
            raise ValueError("Document the source and applicability of every uncertainty")
        paths = [p for a in self.axes for p in a.paths] + [u.path for u in self.uncertainty]
        if len(set(paths)) != len(paths) or len(self.axes) + len(self.uncertainty) > 30:
            raise ValueError("Choose up to 30 distinct variables without overlapping paths")
        n = len(self.base.designs) * math.prod(len(a.values) for a in self.axes)
        if n > 100 or n * self.count > 1000:
            raise ValueError("Reduce to 100 designs and 1,000 total trial evaluations")
        names = [a.name for a in self.axes]
        measures = {m.name for m in [*self.base.requirements, *self.base.objectives]}
        reserved = {
            "design",
            "architecture",
            "classification",
            "compliance_pct",
            "failed",
            "passed",
            "unknown",
            "dominated_by",
            "index",
            "draw",
            "status",
            "error",
            "worst_margin",
            "design_id",
            "windows",
            "delivered_mb",
            "minimum_wh",
            "peak_mb",
            "rejections",
            "input_sha256",
            "__proto__",
            "constructor",
            "prototype",
        }
        if (
            len(set(names)) != len(names)
            or set(names) & (measures | reserved)
            or measures & reserved
        ):
            raise ValueError("Choose distinct variable and measurement names")
        if any(not a.name.strip() or len(set(a.values)) != len(a.values) for a in self.axes):
            raise ValueError("Supply distinct grid values and nonblank names")
        if set(self.goals) - (set(names) | measures | {"compliance_pct"}):
            raise ValueError("Select an axis, requirement, objective or compliance_pct")
        for m in [*self.base.requirements, *self.base.objectives]:
            if m.query.provider in ("changes", "campaign", "verification", "residuals"):
                raise ValueError("Use a single-trial measure")
        return self


class TradeResult(Contract):
    version: Literal["3"] = "3"
    study: TradeStudy
    created: str
    trials: list[Row] = Field(min_length=1, max_length=1000)
    designs: list[Row] = Field(min_length=1, max_length=100)
    selection: dict[str, str] | None = None
    verification: Row = Field(
        default_factory=lambda: {"status": "provisional", "rows": [], "issues": []}
    )
    fingerprint: str

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.fingerprint != digest(self.model_dump(exclude={"fingerprint"})):
            raise ValueError("Snapshot fingerprint mismatch")
        if len(self.designs) * self.study.count != len(self.trials) or any(
            t["index"] != i for i, t in enumerate(self.trials)
        ):
            raise ValueError("Incomplete trade")
        from .trade_analysis import classify

        if self.designs != classify(self.study, self.trials):
            raise ValueError("Trade classifications disagree with evidence")
        if self.selection is not None and (
            self.selection.get("design") not in {d["design"] for d in self.designs}
            or not self.selection.get("reason", "").strip()
        ):
            raise ValueError("Choose a design and record a rationale")
        if self.selection and "index" in self.selection:
            index = int(self.selection["index"])
            if (
                not 0 <= index < len(self.trials)
                or self.trials[index]["design"] != self.selection["design"]
            ):
                raise ValueError("Selected trial belongs to another design")
        v = self.verification
        if (
            v.get("status") not in ("verified", "provisional", "inconclusive")
            or not isinstance(v.get("issues"), list)
            or not isinstance(v.get("rows"), list)
        ):
            raise ValueError("Invalid verification evidence")
        if v["status"] == "verified" and (
            v["issues"]
            or [(r["level"], r["index"]) for r in v["rows"]]
            != [(level, i) for level in range(3) for i in range(len(self.trials))]
        ):
            raise ValueError("Incomplete verification")
        return self


def snapshot(**data: Any) -> TradeResult:
    raw = TradeResult.model_construct(**data).model_dump(mode="json", exclude={"fingerprint"})
    return TradeResult.model_validate(dict(raw, fingerprint=digest(raw)))


def fields(study: Study, models: ModelRegistry) -> dict[str, str]:
    """Editable scalar paths common to the compared designs. Never vary solver settings."""

    def walk(data: object, path: str, found: dict[str, str]) -> None:
        if isinstance(data, dict):
            for k, v in data.items():
                if k not in ("record", "rows", "earth_orientation", "settings", "sources"):
                    walk(v, path + "." + k, found)
        elif isinstance(data, list):
            for i, el in enumerate(data):
                walk(el, path + "." + str(i), found)
        elif number(data):
            leaf = path.split(".")[-1]
            units = unit(leaf) or {
                "mm": "mm",
                "um": "µm",
                "ms": "ms",
                "mhz": "MHz",
                "dbi": "dBi",
                "wh": "Wh",
                "w": "W",
                "mb": "MB",
                "s": "s",
                "m": "m",
                "deg": "deg",
                "km": "km",
                "db": "dB",
                "dbm": "dBm",
                "px": "px",
                "percent": "%",
                "mbps": "Mbit/s",
                "deg_s2": "deg/s²",
            }.get(leaf.split("_")[-1], "")
            if leaf.endswith("_deg_s2"):
                units = "deg/s²"
            if leaf in ("priority", "platform_count"):
                units = "1"
            if units:
                found[path] = units
        elif isinstance(data, str) and path.split(".")[-1] in (
            "time",
            "start",
            "end",
            "earliest",
            "deadline",
            "locked_start",
        ):
            found[path] = "s"

    common: dict[str, str] | None = None
    for sc in study.designs.values():
        d = sc.model_dump()
        values: dict[str, str] = {}
        for k in ("satellites", "facilities", "engineering", "sensors", "analyses"):
            walk(d.get(k), k, values)
        values["analyses." + study.analysis + ".platform_count"] = "1"
        common = (
            values if common is None else {p: u for p, u in common.items() if values.get(p) == u}
        )
    out = common or {}
    models.check(study.models)
    for m in study.models:
        key = m.identity.id
        props = models.registry.get(key).describe()["parameters"]["properties"]
        for p, v in m.parameters.items():
            if number(v):
                out[f"model.{key}.{p}"] = props[p]["unit"]
    return out


def _inputs(spec: TradeStudy, arch: str, values: Row) -> Study:
    base = spec.base
    d = base.designs[arch].model_dump()
    selections = [x.model_dump() for x in base.models]
    for path, x in values.items():
        if path.startswith("model."):
            _, mid, key = path.split(".")
            params = next(m["parameters"] for m in selections if m["identity"]["id"] == mid)
            node, leaf, old = params, key, params[key]
        else:
            node, leaf, old = resolve(d, path)
        if type(old) is int:
            if not float(x).is_integer():
                raise ValueError("Use whole values for " + path)
            x = int(x)
        if leaf == "platform_count":
            order = list(dict.fromkeys(d["sensors"][k]["platform"] for k in node["sensors"]))
            if not 1 <= x <= len(order):
                raise ValueError("Active platform count exceeds selected fleet")
            node["sensors"] = [
                k for k in node["sensors"] if d["sensors"][k]["platform"] in order[:x]
            ]
        elif isinstance(old, str):
            node[leaf] = (
                (datetime.fromisoformat(old) + timedelta(seconds=x))
                .isoformat()
                .replace("+00:00", "Z")
            )
        else:
            node[leaf] = x
    raw = base.model_dump(exclude={"designs"})
    raw["designs"] = {arch: d}
    if selections:
        raw["models"] = selections
    return Study.model_validate(raw)


def _grid(spec: TradeStudy) -> Iterator[Row]:
    rng = random.Random(spec.seed)
    draws = [{u.path: u.draw(rng) for u in spec.uncertainty} for _ in range(spec.count)]
    index = 0
    for arch in spec.base.designs:
        for vals in itertools.product(*(a.values for a in spec.axes)):
            axes = {a.name: x for a, x in zip(spec.axes, vals, strict=True)}
            paths = {p: axes[a.name] for a in spec.axes for p in a.paths}
            name = arch + "".join(
                f" / {a.name} {axes[a.name]:.15g}" + (" " + a.unit if a.unit != "1" else "")
                for a in spec.axes
            )
            for draw, noise in enumerate(draws):
                yield dict(
                    index=index,
                    architecture=arch,
                    design=name,
                    axes=axes,
                    draw=draw,
                    inputs={**paths, **noise},
                )
                index += 1


def _resolved(study: TradeStudy, models: ModelRegistry) -> TradeStudy:
    from .decisions import check_measurements

    spec = TradeStudy.model_validate(study.model_dump())
    check_measurements(spec.base)
    models.check(spec.base.models)
    # JSON transports can serialize 300.0 as 300. Use the pinned contract for types.
    spec.base.models[:] = [models.select(m.identity.id, m.parameters) for m in spec.base.models]
    return spec


def preview_trade(
    study: TradeStudy, *, models: ModelRegistry | None = None, cancel: Cancel = never
) -> Row:
    models = models or ModelRegistry()
    spec = _resolved(study, models)
    allowed = fields(spec.base, models)
    for path, u in [(p, a.unit) for a in spec.axes for p in a.paths] + [
        (v.path, v.unit) for v in spec.uncertainty
    ]:
        if path not in allowed or allowed[path] != u:
            raise ValueError(
                f"Unknown or incompatible variable {path}. Expected unit {allowed.get(path, 'unavailable')}"
            )
    total = 0
    largest = 0
    designs: set[str] = set()
    seen: set[str] = set()
    for row in _grid(spec):
        if cancel():
            raise Cancelled("Trade cancelled")
        trial = _inputs(spec, row["architecture"], row["inputs"])
        if not row["draw"]:
            key = digest(
                [
                    next(iter(trial.designs.values())).model_dump(),
                    [m.model_dump() for m in trial.models],
                ]
            )
            if key in seen or row["design"] in designs:
                raise ValueError("Duplicate design configurations or labels")
            designs.add(row["design"])
            seen.add(key)
        models.check(trial.models)
        estimate = estimate_study(trial, spec.detail)
        if estimate["unavailable"]:
            raise ValueError("Use Full for " + ", ".join(estimate["unavailable"]))
        total += estimate["estimated"]
        largest = max(largest, estimate["estimated"])
    return dict(
        designs=len(designs),
        trials=len(designs) * spec.count,
        estimated=total,
        largest=largest,
        detail=spec.detail,
        definition_sha256=digest(spec.model_dump()),
        design_names=sorted(designs),
    )


def trial_result(
    study: Study, row: Row, level: int, detail: Detail, models: ModelRegistry, cancel: Cancel
) -> Row:
    if level:
        raw = study.model_dump()
        for scenario in raw["designs"].values():
            settings = scenario["analyses"][study.analysis]["settings"]
            for field in ("sample_step_s", "search_step_s", "tolerance_s"):
                settings[field] = max(0.000001, settings[field] / 2**level)
        study = Study.model_validate(raw)
    data = dict(row, input_sha256=digest(study.model_dump()), level=level)
    if cancel():
        raise Cancelled("Trade cancelled")
    try:
        result = run_study(study, cancel, detail=detail, models=models, _refine=bool(level))
        c = result.cases[0]
        report = c.report["result"]
        conv = convergence_rows(result, level)[0]
        schedule = c.schedule
        return dict(
            data,
            checks=c.checks,
            objectives=c.objectives,
            status=c.status,
            completed=conv["completed"],
            pair_ids={
                k: {"sensor": v["sensor"], "target": v["target"]}
                for k, v in c.report["pairs"].items()
            },
            pair_counts=conv["pair_counts"],
            windows=conv["windows"],
            delivered_mb=conv["delivered_mb"],
            minimum_wh=conv.get("minimum_wh"),
            peak_mb=conv.get("peak_mb"),
            rejections=schedule.get("rejected", {}),
            models={k: v.model_dump() for k, v in c.model_results.items()},
            mission_sha256=report["mission_sha256"],
            environment=report["environment"],
            warnings=c.report.get("warnings", []),
        )
    except (ValueError, OverflowError, MissionError) as exc:
        if cancel() or isinstance(exc, Cancelled):
            raise Cancelled("Trade cancelled") from exc
        return dict(data, status="UNDETERMINED", error=str(exc), checks=[], objectives=[])


def run_trade(
    study: TradeStudy,
    *,
    models: ModelRegistry | None = None,
    progress: Progress = silent,
    cancel: Cancel = never,
) -> TradeResult:
    from .trade_analysis import classify

    models = models or ModelRegistry()
    study = _resolved(study, models)
    view = preview_trade(study, models=models, cancel=cancel)
    rows = []
    for row in _grid(study):
        progress(
            dict(phase="Trade · " + row["design"], completed=row["index"], total=view["trials"])
        )
        single = _inputs(study, row["architecture"], row["inputs"])
        rows.append(trial_result(single, row, 0, study.detail, models, cancel))
    if cancel():
        raise Cancelled("Trade cancelled")
    return snapshot(
        study=study,
        created=datetime.now(UTC).isoformat(),
        trials=rows,
        designs=classify(study, rows),
    )


def trial_study(result: TradeResult, index: int) -> Study:
    """Resolve exactly one recorded trial without loading or running a model."""
    if type(index) is not int or not 0 <= index < len(result.trials):
        raise ValueError("Choose a valid trial index")
    row = result.trials[index]
    trial = _inputs(result.study, row["architecture"], row["inputs"])
    if digest(trial.model_dump()) != row["input_sha256"]:
        raise ValueError("Changed trial inputs")
    return trial


def replay_trade(
    result: TradeResult,
    index: int,
    *,
    models: ModelRegistry | None = None,
    detail: Detail | None = None,
    cancel: Cancel = never,
) -> StudyResult:
    trial = trial_study(result, index)
    return run_study(trial, cancel, models=models, detail=detail or result.study.detail)
