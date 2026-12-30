"""Deterministic, bounded scenario sampling. Materialized inputs travel with each run."""

import random
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, Self

from pydantic import Field, model_validator

from ..contracts import Contract
from ..errors import MissionError
from ..mission import MAX_BYTES
from .execution import STUDY_LIMIT, Cancelled, Detail, Progress, silent, validate_detail
from .models import Scenario


class Variable(Contract):
    path: str
    low: float | None = None
    high: float | None = None
    choices: list[float] | None = Field(default=None, min_length=1, max_length=100)
    mean: float | None = None
    sigma: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def check(self) -> Self:
        if self.choices is not None:
            if any(x is not None for x in (self.low, self.high, self.mean, self.sigma)):
                raise ValueError("Supply choices or bounds")
        elif (
            self.low is None
            or self.high is None
            or self.low > self.high
            or (self.mean is None) != (self.sigma is None)
        ):
            raise ValueError(
                "Supply ordered bounds. Bounded normal needs both mean and standard deviation"
            )
        return self

    def draw(self, rng: random.Random) -> float:
        if self.choices:
            return rng.choice(self.choices)
        assert self.low is not None and self.high is not None
        if self.mean is None:
            return rng.uniform(self.low, self.high)
        assert self.sigma
        for _ in range(100):
            v = rng.gauss(self.mean, self.sigma)
            if self.low <= v <= self.high:
                return v
        raise ValueError(f"No accepted draw for {self.path} after 100 attempts")


class Sweep(Contract):
    seed: int
    count: int = Field(ge=1, le=100)
    variables: list[Variable] = Field(min_length=1, max_length=30)


def resolve(d: dict[str, Any], path: str) -> tuple[Any, Any, Any]:
    keys = path.split(".")
    if (
        keys[0] not in {"satellites", "facilities", "engineering", "sensors", "analyses"}
        or len(keys) < 3
    ):
        raise ValueError("Choose an editable engineering field")
    node: Any = d
    try:
        for key in keys[:-1]:
            node = node[int(key)] if isinstance(node, list) and key.isdigit() else node[key]
        leaf: Any = keys[-1]
        if leaf == "platform_count" and keys[0] == "analyses" and len(keys) == 3:
            return node, leaf, len({d["sensors"][i]["platform"] for i in node["sensors"]})
        if isinstance(node, list) and leaf.isdigit():
            leaf = int(leaf)
        old = node[leaf]
        if isinstance(old, str) and leaf in (
            "time",
            "start",
            "end",
            "earliest",
            "deadline",
            "locked_start",
        ):
            return node, leaf, old
        if type(old) not in (int, float) or any(
            k in keys for k in ("record", "rows", "earth_orientation")
        ):
            raise ValueError("Only numeric design inputs and UTC offsets are variable")
        return node, leaf, old
    except (TypeError, IndexError, KeyError) as exc:
        raise ValueError("Unknown design field " + path) from exc


def generate(s: Scenario, spec: dict[str, Any]) -> list[dict[str, Any]]:
    sweep = Sweep.model_validate(spec)
    if len({v.path for v in sweep.variables}) != len(sweep.variables):
        raise ValueError("Choose each variable once")
    if len(s.model_dump_json().encode()) * sweep.count > MAX_BYTES * 4:
        raise ValueError("Reduce total variant input size below 16 MiB")
    root = s.model_dump()
    for variable in sweep.variables:
        resolve(root, variable.path)
    rng = random.Random(sweep.seed)
    rows = []
    for index in range(sweep.count):
        d = s.model_dump()
        draws: dict[str, Any] = {}
        try:
            for v in sweep.variables:
                node, leaf, old = resolve(d, v.path)
                x = v.draw(rng)
                if isinstance(old, int):
                    x = round(x)
                draws[v.path] = x
                if leaf == "platform_count":
                    order = list(
                        dict.fromkeys(d["sensors"][i]["platform"] for i in node["sensors"])
                    )
                    if not 1 <= x <= len(order):
                        raise ValueError("Active platform count exceeds selected fleet")
                    node["sensors"] = [
                        i for i in node["sensors"] if d["sensors"][i]["platform"] in order[: int(x)]
                    ]
                elif isinstance(old, str):
                    node[leaf] = (
                        (datetime.fromisoformat(old) + timedelta(seconds=x))
                        .isoformat()
                        .replace("+00:00", "Z")
                    )
                else:
                    node[leaf] = x
            rows.append(
                dict(index=index, draws=draws, scenario=Scenario.model_validate(d).model_dump())
            )
        except (ValueError, OverflowError) as exc:
            rows.append(dict(index=index, draws=draws, error=str(exc)))
    return rows


def campaign(
    s: Scenario,
    analysis: str,
    spec: dict[str, Any],
    goal: str = "priority",
    preview: bool = False,
    *,
    cancel: Callable[[], bool] = lambda: False,
    progress: Progress = silent,
    detail: Detail = "full",
) -> dict[str, Any]:
    import numpy as np

    from . import _preflight, plan, run_analysis

    validate_detail(detail)

    rows = generate(s, spec)
    total = 0
    for row in rows:
        if "error" in row:
            continue
        try:
            estimate = _preflight(
                Scenario.model_validate(row["scenario"]), analysis, detail=detail
            )["estimated"]
            row["estimated"] = estimate
            total += estimate
        except (ValueError, MissionError) as exc:
            row["error"] = str(exc)
    result: dict[str, Any] = dict(
        generator_version="1",
        spec=spec,
        analysis=analysis,
        goal=goal,
        estimated=total,
        limit=STUDY_LIMIT,
        detail=detail,
        runs=rows,
    )
    if preview:
        return result
    if total > STUDY_LIMIT:
        raise ValueError(
            "Campaign exceeds 6,000,000 estimated evaluations. Reduce variants or shorten the interval."
        )
    stats: dict[str, list[float]] = {}
    for row in rows:
        if cancel():
            raise ValueError("Study cancelled")
        if "error" in row:
            continue
        try:
            doc = Scenario.model_validate(row["scenario"])
            progress(dict(phase="Campaign", completed=row["index"], total=len(rows)))
            report = run_analysis(doc, analysis, detail=detail, cancel=cancel)
            row["mission_sha256"] = report["result"]["mission_sha256"]
            row["environment"] = report["result"]["environment"]
            row["warnings"] = report.get("warnings", [])
            coverage = report["coverage"]["steps"]["coverage"]["output"]["targets"]
            valid = [v for v in coverage.values() if v]
            metrics = dict(
                coverage_s=sum(v["covered_seconds"] for v in valid),
                longest_gap_s=max(v["longest_gap_seconds"] for v in valid),
            )
            if doc.engineering and doc.engineering.requests:
                scheduled = plan(report, goal, cancel=cancel)
                row["rejections"] = scheduled["rejected"]
                row["deliveries"] = scheduled["deliveries"]
                metrics.update(
                    {
                        k: scheduled[k]
                        for k in ("completed", "active_wh", "collected_mb", "delivered_mb")
                    }
                )
                metrics["deliveries_complete"] = sum(
                    d["complete"] for d in scheduled["deliveries"].values()
                )
                metrics["rejected"] = len(scheduled["rejected"])
                for pid, trace in scheduled["resources"].items():
                    if trace[0]["battery_wh"] is not None:
                        metrics[pid + "_min_wh"] = min(t["battery_wh"] for t in trace)
                    if trace[0]["storage_mb"] is not None:
                        metrics[pid + "_peak_mb"] = max(t["storage_mb"] for t in trace)
            row["metrics"] = metrics
            row["input_sha256"] = report["result"]["input_sha256"]
            for k, val in metrics.items():
                stats.setdefault(k, []).append(val)
        except Cancelled:
            raise
        except (ValueError, MissionError, OverflowError) as exc:
            row["error"] = str(exc)
    progress(dict(phase="Campaign", completed=len(rows), total=len(rows)))
    result["failures"] = sum("error" in row for row in rows)
    result["summary"] = {
        k: dict(
            zip(
                ["min", "p05", "p50", "p95", "max"],
                np.percentile(values, [0, 5, 50, 95, 100]).tolist(),
                strict=True,
            )
        )
        for k, values in stats.items()
    }
    return result
