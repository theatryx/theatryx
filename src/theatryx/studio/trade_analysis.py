"""Feasibility, native precision Pareto comparisons and paired sensitivity."""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from datetime import UTC, datetime
from statistics import median
from typing import Any

from ..errors import MissionError
from .decisions import assess, check_measurements, example_study
from .execution import Cancel, Cancelled, Progress, never, silent
from .extensions import ModelRegistry
from .providers import Row, number
from .trades import TradeResult, TradeStudy, _inputs, digest, snapshot, trial_result


def trade_example(key: str, models: ModelRegistry | None = None) -> TradeStudy:
    if key == "network":
        base = example_study("network").model_dump()
        base["designs"] = {"Ground network": base["designs"]["Alternative"]}
        base["name"] = "Ground network sizing"
        return TradeStudy.model_validate(
            dict(
                base=base,
                axes=[
                    dict(
                        name="Stations",
                        paths=["analyses.opportunities.platform_count"],
                        unit="1",
                        values=[1, 2],
                    ),
                    dict(
                        name="Mask",
                        paths=[
                            "facilities.coast.minimum_elevation_deg",
                            "facilities.east.minimum_elevation_deg",
                        ],
                        unit="deg",
                        values=[5, 10, 15, 20],
                    ),
                ],
                goals={"Stations": "min", "Longest blackout": "min", "Coverage": "max"},
            )
        )
    if key == "regional":
        base = example_study("regional-base").model_dump()
        base["name"] = "Regional mission sizing"
        platforms = next(iter(base["designs"].values()))["engineering"]["platforms"]
        return TradeStudy.model_validate(
            dict(
                base=base,
                axes=[
                    dict(
                        name="Battery",
                        paths=[
                            "engineering.platforms." + p + ".power." + k
                            for p in platforms
                            for k in ("capacity_wh", "initial_wh")
                        ],
                        unit="Wh",
                        values=[15, 20],
                    ),
                    dict(
                        name="Storage",
                        paths=[
                            "engineering.platforms." + p + ".storage.capacity_mb" for p in platforms
                        ],
                        unit="MB",
                        values=[100, 150],
                    ),
                ],
                goals={"Battery": "min", "Storage": "min"},
            )
        )
    if key not in ("image", "robustness", "delivery"):
        raise ValueError("Choose network, delivery, image, robustness or regional")
    raw = example_study("image").model_dump()
    raw["name"] = "Imaging and downlink trade"
    raw["objective"] = (
        "Which camera and transmitter combinations deliver 60 MB by 00:10 UTC?"
        if key == "delivery"
        else "Which designs meet the 55 m imaging limit and analyst deadline? Compare transmitter power with remaining time."
    )
    raw["designs"] = {
        k.split(" / ")[0]: v for k, v in raw["designs"].items() if k.endswith("100 mm")
    }
    goals = {"Power": "min"}
    axes = [
        dict(
            name="Lens",
            paths=["engineering.sensors.camera.optics.focal_mm"],
            unit="mm",
            values=[50, 100],
        ),
        dict(
            name="Power",
            paths=["engineering.sensors.downlink.radio.tx_dbm"],
            unit="dBm",
            values=[37, 40, 43, 46],
        ),
    ]
    if key != "delivery":
        if not models or "processing" not in models.identities:
            raise ValueError(
                "Enable the installed processing example with --enable-model theatryx-example-processing"
            )
        raw.update(
            version="2", models=[models.select("processing", {"processing_s": 300}).model_dump()]
        )
        raw["requirements"].append(
            dict(
                name="Ready by deadline",
                field="margin_s",
                query=dict(provider="model.processing", where={"request": ["survey"]}),
                op=">=",
                limit=0,
            )
        )
        goals["Ready by deadline"] = "max"
    if key == "robustness":
        raw["name"] = "Processing uncertainty"
        raw["designs"] = {"Baseline": raw["designs"]["Baseline"]}
        return TradeStudy.model_validate(
            dict(
                base=raw,
                axes=[dict(axes[1], values=[40, 43, 46])],
                goals={"Power": "min", "compliance_pct": "max"},
                seed=42,
                count=25,
                compliance_pct=80,
                uncertainty=[
                    dict(
                        path="model.processing.processing_s",
                        low=300,
                        high=380,
                        unit="s",
                        source="Synthetic engineering assumption spanning both delay thresholds",
                        applicability="Constant post-delivery processing, no queues or contention",
                        illustrative=True,
                    )
                ],
            )
        )
    return TradeStudy.model_validate(dict(base=raw, axes=axes, goals=goals))


def _status(checks: list[Row]) -> str:
    states = {x["status"] for x in checks if x["mandatory"]}
    return next((s for s in ("FAIL", "UNDETERMINED", "PASS") if s in states), "UNDETERMINED")


def measures(t: Row) -> Row:
    return {
        **{o["name"]: o["actual"] for o in t["objectives"]},
        **{m["name"]: m["actual"] for m in t["checks"]},
    }


def classify(spec: TradeStudy, trials: list[Row]) -> list[Row]:
    grouped: dict[str, list[Row]] = defaultdict(list)
    for t in trials:
        grouped[t["design"]].append(t)
    designs = []
    scores: dict[str, tuple[float, ...]] = {}
    for name, group in grouped.items():
        n = len(group)
        passed = sum(t["status"] == "PASS" for t in group)
        failed = sum(t["status"] == "FAIL" for t in group)
        unknown = n - passed - failed
        d: Row = dict(
            design=name,
            architecture=group[0]["architecture"],
            **group[0]["axes"],
            passed=passed,
            failed=failed,
            unknown=unknown,
            compliance_pct=100 * passed / n,
        )
        for k in {m.name: None for m in [*spec.base.requirements, *spec.base.objectives]}:
            vals: list[Any] = [measures(t).get(k) for t in group]
            d[k] = median(vals) if all(number(x) for x in vals) else None
        d["dominated_by"] = ""
        if 100 * (passed + unknown) / n < spec.compliance_pct:
            d["classification"] = "Infeasible"
        elif (
            d["compliance_pct"] < spec.compliance_pct
            or any(not number(d[k]) for k in spec.goals)
            or (unknown and "compliance_pct" in spec.goals)
        ):
            d["classification"] = "Undetermined"
        else:
            scores[name] = tuple(
                d[k] * (1 if direction == "min" else -1) for k, direction in spec.goals.items()
            )
        designs.append(d)
    for d in designs:
        if "classification" in d:
            continue
        own = scores[d["design"]]
        better = [
            k
            for k, v in scores.items()
            if v != own and all(a <= b for a, b in zip(v, own, strict=True))
        ]
        d.update(
            classification="Dominated" if better else "Pareto optimal",
            dominated_by=" | ".join(better),
        )
    return designs


def compare_trade(
    result: TradeResult,
    *,
    limits: dict[str, float] | None = None,
    compliance_pct: float | None = None,
    goals: dict[str, str] | None = None,
    selection: dict[str, str] | None = None,
) -> TradeResult:
    """Reassess saved evidence only. Preserve the original physical simulation."""
    check_measurements(result.study.base)
    raw = result.study.model_dump()
    if limits:
        if set(limits) - {m.name for m in result.study.base.requirements}:
            raise ValueError("Unknown requirement")
        for r in raw["base"]["requirements"]:
            r["limit"] = limits.get(r["name"], r["limit"])
    if compliance_pct is not None:
        raw["compliance_pct"] = compliance_pct
    if goals is not None:
        raw["goals"] = goals
    spec = TradeStudy.model_validate(raw)
    rows = deepcopy(result.trials)
    same = spec == result.study
    if not same:
        for t in rows:
            if not t.get("error"):
                for m, req in zip(t["checks"], spec.base.requirements, strict=True):
                    m.update(assess(req, m["actual"]))
                t["status"] = _status(t["checks"])
            t["input_sha256"] = digest(_inputs(spec, t["architecture"], t["inputs"]).model_dump())
    return snapshot(
        study=spec,
        trials=rows,
        designs=classify(spec, rows),
        created=datetime.now(UTC).isoformat(),
        selection=selection,
        **({"verification": result.verification} if same else {}),
    )


def verify_trade(
    result: TradeResult,
    *,
    models: ModelRegistry | None = None,
    minimum_event_s: float | None = None,
    cancel: Cancel = never,
    progress: Progress = silent,
) -> TradeResult:
    """Recompute all decision evidence on both refinements, using the original draws."""
    models = models or ModelRegistry()
    spec = result.study
    check_measurements(spec.base)
    models.check(spec.base.models)
    from .verification import event_risk, event_scope, probe_pairs

    scope = [event_scope(minimum_event_s)]
    requested: set[tuple[int, str]] = set()

    issues = []
    probed: set[tuple[int, str]] = set()
    rows: list[Row] = []
    base = result.trials

    def record(t: Row) -> Row:
        return {
            k: t.get(k)
            for k in (
                "level",
                "index",
                "design",
                "draw",
                "status",
                "windows",
                "completed",
                "checks",
                "pair_counts",
                "objectives",
                "mission_sha256",
                "delivered_mb",
                "minimum_wh",
                "peak_mb",
                "error",
                "input_sha256",
            )
        }

    rows.extend(record(t) for t in base)
    complete = True
    stable = True
    for level in (1, 2):
        group: list[Row] = []
        for t in base:
            if cancel():
                raise Cancelled("Trade cancelled")
            progress(
                dict(
                    phase="Refinement " + str(level) + " · " + t["design"],
                    completed=len(group),
                    total=len(base),
                )
            )
            study = _inputs(spec, t["architecture"], t["inputs"])
            if digest(study.model_dump()) != t["input_sha256"]:
                raise ValueError("Changed trial inputs")
            x = trial_result(
                study,
                {k: t[k] for k in ("architecture", "index", "axes", "design", "draw", "inputs")},
                level,
                spec.detail,
                models,
                cancel,
            )
            group.append(x)
            rows.append(record(x))
            label = f"Trial {t['index']} · level {level}"
            if t.get("error") or x.get("error"):
                complete = False
                issues.append(f"{label} · {t.get('error') or x.get('error')}")
                continue
            if level == 1:
                risk, suspects = event_risk(
                    study, t["architecture"], t["pair_counts"], t["pair_ids"], minimum_event_s
                )
                if risk:
                    issues.append(f"Trial {t['index']} · {risk}")
                    requested.update((t["index"], p) for p in suspects)
            else:
                suspects = set()
            for k in ("pair_counts", "completed", "status"):
                if t[k] != x[k] or (k == "pair_counts" and suspects):
                    if k == "pair_counts":
                        changed = {pair for pair, count in t[k].items() if x[k].get(pair) != count}
                        changed.update(suspects)
                        pairs = {}
                        for pair in sorted(changed):
                            ident = (t["index"], pair)
                            requested.add(ident)
                            if ident not in probed and len(probed) < 8:
                                pairs[t["architecture"], pair] = t["pair_ids"][pair]
                                probed.add(ident)
                        if pairs:
                            try:
                                issues.extend(
                                    f"{label} · {msg}"
                                    for msg in probe_pairs(
                                        study, pairs, cancel, progress, minimum_event_s
                                    )
                                )
                            except MissionError as err:
                                issues.append(f"{label} · shifted probe unavailable · {err}")
                    if t[k] != x[k]:
                        issues.append(f"{label} · {k} changed")
                    stable = False
            for a, b in zip(t["checks"], x["checks"], strict=True):
                if a["mandatory"] and a["status"] != b["status"]:
                    issues.append(
                        f"{label} · {a['name']} changed from {a['status']} to {b['status']}"
                    )
                    stable = False
            if "UNDETERMINED" in (x["status"], t["status"]):
                issues.append(label + " · missing mandatory evidence")
        refined = classify(spec, group)
        for old, new in zip(result.designs, refined, strict=True):
            for k in ("classification", "passed", "unknown", "failed"):
                if old[k] != new[k]:
                    stable = False
                    issues.append(
                        f"{old['design']} · level {level} · {k} changed from {old[k]} to {new[k]}"
                    )
            if new["classification"] == "Undetermined":
                issues.append(new["design"] + " · incomplete comparison")
    if cancel():
        raise Cancelled("Trade cancelled")
    if requested:
        scope.append(f"Diagnostic probes for {len(probed)} of {len(requested)} trial pairs.")
    status = (
        "provisional" if not complete else "inconclusive" if issues or not stable else "verified"
    )
    return snapshot(
        study=spec,
        created=result.created,
        trials=base,
        designs=result.designs,
        selection=result.selection,
        verification=dict(
            status=status,
            issues=issues,
            rows=rows,
            minimum_event_s=minimum_event_s,
            scope=" ".join(scope)
            + " All trials, two finer time grids. Numerical stability only. No measured validation or automatic selection.",
        ),
    )


def _rank(values: list[float]) -> list[float]:
    ordered = sorted(values)
    return [ordered.index(x) + (ordered.count(x) + 1) / 2 for x in values]


def _sensitivity(result: TradeResult) -> list[Row]:
    import numpy as np

    rows: list[Row] = []
    spec = result.study
    for a in spec.axes:
        groups: dict[Any, list[Row]] = defaultdict(list)
        for d in result.designs:
            groups[d["architecture"], *(d[b.name] for b in spec.axes if a != b)].append(d)
        for group in groups.values():
            group.sort(key=lambda d: d[a.name])
            for left, right in zip(group, group[1:], strict=False):
                for k in [
                    "compliance_pct",
                    *dict.fromkeys(
                        m.name for m in [*spec.base.requirements, *spec.base.objectives]
                    ),
                ]:
                    x, y = left[k], right[k]
                    rows.append(
                        dict(
                            variable=a.name,
                            metric=k,
                            low=left[a.name],
                            high=right[a.name],
                            start=left["design"],
                            end=right["design"],
                            delta=y - x if number(x) and number(y) else None,
                            threshold_bracket=(left["compliance_pct"] >= spec.compliance_pct)
                            != (right["compliance_pct"] >= spec.compliance_pct)
                            if not (left["unknown"] or right["unknown"])
                            else None,
                            statistic="paired change",
                            samples=spec.count,
                        )
                    )
    for u in spec.uncertainty:
        if u.choices:
            continue
        for d in result.designs:
            group = [t for t in result.trials if t["design"] == d["design"]]
            xs = [t["inputs"][u.path] for t in group]
            for k in dict.fromkeys(
                m.name for m in [*spec.base.requirements, *spec.base.objectives]
            ):
                ys: list[Any] = [measures(t).get(k) for t in group]
                if (
                    len(xs) < 3
                    or not all(number(y) for y in ys)
                    or len(set(xs)) < 2
                    or len(set(ys)) < 2
                ):
                    continue
                rows.append(
                    dict(
                        variable=u.path,
                        metric=k,
                        start=d["design"],
                        statistic="Spearman",
                        samples=len(xs),
                        correlation=float(np.corrcoef(_rank(xs), _rank(ys))[0, 1]),
                    )
                )
    return rows


def query_trade(result: TradeResult, provider: str = "designs") -> list[Row]:
    import numpy as np

    if provider == "designs":
        return deepcopy(result.designs)
    if provider == "pareto":
        return [dict(d) for d in result.designs if d["classification"] == "Pareto optimal"]
    if provider == "convergence":
        return list(result.verification["rows"])
    if provider == "sensitivity":
        return _sensitivity(result)
    if provider == "uncertainty":
        summary = []
        for d in result.designs:
            group = [t for t in result.trials if t["design"] == d["design"]]
            for m in result.study.base.requirements:
                checks = [c for t in group for c in t["checks"] if c["name"] == m.name]
                values = [x["actual"] for x in checks if number(x["actual"])]
                margins = [x["margin"] for x in checks if number(x["margin"])]
                quantiles = (
                    np.percentile(values, [0, 5, 50, 95, 100]).tolist() if values else [None] * 5
                )
                summary.append(
                    dict(
                        design=d["design"],
                        metric=m.name,
                        unit=checks[0]["unit"] if checks else "",
                        minimum=quantiles[0],
                        p05=quantiles[1],
                        median=quantiles[2],
                        p95=quantiles[3],
                        maximum=quantiles[4],
                        worst_margin=min(margins, default=None),
                        samples=len(values),
                        total=len(group),
                        passed=sum(c["status"] == "PASS" for c in checks),
                        unresolved=len(group) - len(values),
                    )
                )
        return summary
    rows: list[Row] = []
    for t in result.trials:
        meta = {k: t[k] for k in ("index", "design", "draw")}
        if provider == "trials":
            rows.append(
                {
                    **meta,
                    **t["axes"],
                    **measures(t),
                    **{
                        k: t.get(k)
                        for k in (
                            "status",
                            "windows",
                            "delivered_mb",
                            "minimum_wh",
                            "peak_mb",
                            "error",
                            "rejections",
                            "input_sha256",
                        )
                    },
                }
            )
        elif provider == "variables":
            rows.append({**meta, **t["inputs"]})
        elif provider in ("requirements", "objectives"):
            rows.extend(
                {**meta, **m} for m in t["checks" if provider == "requirements" else provider]
            )
        elif provider == "models":
            rows.extend(
                {**meta, "model": k, **r} for k, v in t.get("models", {}).items() for r in v["rows"]
            )
        else:
            raise ValueError("Unknown trade provider")
    return rows
