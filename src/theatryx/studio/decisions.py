"""Versioned study definitions and feasibility-first design comparison."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal, Self

from pydantic import (
    Field,
    PrivateAttr,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from ..contracts import Capability, Contract, NoParameters
from .execution import STUDY_LIMIT, Detail, Progress, execution, silent
from .extensions import ModelRegistry, ModelResult, Selection, calculate, delivery_inputs
from .models import Scenario
from .providers import DataQuery, Row, number, query_data
from .studies import example, examples


class Measure(Contract):
    name: str = Field(min_length=1, max_length=120)
    query: DataQuery
    field: str

    @model_validator(mode="after")
    def measured(self) -> Self:
        if (
            self.query.aliases
            or self.query.group
            or self.query.step_s
            or self.query.precision is not None
            or self.query.provider in ("requirements", "objectives")
        ):
            raise ValueError("Use a single native series without formatting")
        if self.query.statistic != "raw" and self.field != self.query.field:
            raise ValueError("Statistic and measure must use the same field")
        return self


class Objective(Measure):
    direction: Literal["min", "max"] = "max"


class Requirement(Measure):
    op: Literal["<=", ">=", "=", "between"]
    limit: float
    upper: float | None = None
    mandatory: bool = True

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.op == "between" and (self.upper is None or self.upper < self.limit):
            raise ValueError("Choose an ordered range")
        return self


class DashboardTemplate(Contract):
    version: Literal["1"] = "1"
    panels: list[str] = Field(
        default_factory=lambda: ["requirements", "windows", "timeline", "gaps"], max_length=32
    )


class Study(Contract):
    version: Literal["1", "2"] = "1"
    models: list[Selection] = Field(default_factory=list, max_length=8)

    @model_serializer(mode="wrap")
    def definition(self, handler: SerializerFunctionWrapHandler) -> Row:
        data: Row = handler(self)
        if self.version == "1":
            data.pop("models", None)
        return data

    name: str = Field(min_length=1, max_length=150)
    objective: str = ""
    analysis: str = "opportunities"
    designs: dict[str, Scenario] = Field(min_length=1, max_length=10)
    requirements: list[Requirement] = Field(default_factory=list, max_length=40)
    objectives: list[Objective] = Field(default_factory=list, max_length=10)
    goal: Literal["priority", "count", "deadline", "coverage", "energy", "delivery", "manual"] = (
        "priority"
    )
    sweep: Row | None = None
    dashboard: DashboardTemplate = Field(default_factory=DashboardTemplate)
    example_id: str = ""
    change: str = ""

    @model_validator(mode="after")
    def comparable(self) -> Self:
        if bool(self.models) != (self.version == "2"):
            raise ValueError("Extension selections require study version 2")
        if self.models and self.sweep is not None:
            raise ValueError("External calculations are not supported within campaigns")
        providers = {"model." + m.identity.id for m in self.models}
        if len(providers) != len(self.models):
            raise ValueError("Duplicate model selection")
        for measure in [*self.requirements, *self.objectives]:
            if (
                measure.query.provider.startswith("model.")
                and measure.query.provider not in providers
            ):
                raise ValueError("Remove dependent checks before removing a model")
        if self.models:
            for design in self.designs.values():
                if not design.engineering or not any(
                    r.transfer_via for r in design.engineering.requests.values()
                ):
                    raise ValueError(
                        "Each design needs a delivery request for post-delivery models"
                    )
        if any(not k.strip() or self.analysis not in s.analyses for k, s in self.designs.items()):
            raise ValueError("Name each design and select a common analysis ID")
        spans = [s.analyses[self.analysis].interval or s.interval for s in self.designs.values()]
        if any(x != spans[0] for x in spans):
            raise ValueError("Compare designs over the same UTC interval")
        for fields in (self.requirements, self.objectives):
            if len({x.name for x in fields}) != len(fields):
                raise ValueError("Use unique measure names")
        return self


class Case(Contract):
    _checks_data: Row = PrivateAttr(default_factory=dict)
    model_results: dict[str, ModelResult] = Field(default_factory=dict)

    @model_serializer(mode="wrap")
    def snapshot(self, handler: SerializerFunctionWrapHandler) -> Row:
        data: Row = handler(self)
        if not self.model_results:
            data.pop("model_results", None)
        return data

    name: str
    report: Row
    schedule: Row = Field(default_factory=dict)
    batch: Row = Field(default_factory=dict)
    comparison: Row = Field(default_factory=dict)
    states: list[Row] = Field(default_factory=list)
    relative: list[Row] = Field(default_factory=list)
    checks: list[Row] = Field(default_factory=list)
    objectives: list[Row] = Field(default_factory=list)
    status: str = "UNASSESSED"


class StudyResult(Contract):
    version: Literal["1", "2"] = "1"
    study: Study
    created: str
    cases: list[Case]
    ranking: list[list[str]]
    conclusion: str

    @model_validator(mode="after")
    def validate_cases(self) -> Self:
        if self.version != self.study.version:
            raise ValueError("Snapshot version mismatch")
        for case in self.cases:
            if {key: v.selection for key, v in case.model_results.items()} != {
                "model." + v.identity.id: v for v in self.study.models
            }:
                raise ValueError("Snapshot model identity mismatch")
        if [c.name for c in self.cases] != list(self.study.designs):
            raise ValueError("Snapshot design order mismatch")
        for c in self.cases:
            if (
                c.report.get("analysis_id") != self.study.analysis
                or c.report.get("scenario") != self.study.designs[c.name].model_dump()
            ):
                raise ValueError("Snapshot inputs disagree")
            if c.model_results:
                expected = delivery_inputs(self.study.designs[c.name], c.schedule)
                if any(m.inputs != expected for m in c.model_results.values()):
                    raise ValueError("Model inputs disagree with delivery schedule")
        return self


def assess(req: Requirement, actual: float | None) -> Row:
    margin = None
    if actual is not None and number(actual):
        delta = actual - req.limit
        margin = {
            ">=": delta,
            "<=": -delta,
            "=": -abs(delta),
            "between": min(delta, (req.upper or 0.0) - actual),
        }[req.op]
    return dict(
        name=req.name,
        mandatory=req.mandatory,
        limit=req.limit,
        upper=req.upper,
        op=req.op,
        actual=actual,
        margin=margin,
        status="UNDETERMINED" if margin is None else "PASS" if margin >= 0 else "FAIL",
    )


def measurement_warnings(study: Study) -> list[str]:
    return [
        f"Ambiguous measurement {obj.name!r}. Rename it or use the same field and query including units."
        for obj in study.objectives
        for req in study.requirements
        if obj.name == req.name and (obj.field != req.field or obj.query != req.query)
    ]


def check_measurements(study: Study) -> None:
    if warnings := measurement_warnings(study):
        raise ValueError(" ".join(warnings))


def measure(c: Case, m: Requirement | Objective) -> Row:
    q = m.query
    reason = ""
    actual = None
    unit = ""
    scope: Row = {}
    try:
        data = query_data(c, q)
        col = m.field if q.statistic == "raw" else "value"
        unit = data["units"].get(col, "")
        scope = data["scope"]
        if scope["missing"]:
            raise ValueError(
                "No provider evidence for the selected "
                + ", ".join(f"{k} ({', '.join(ids)})" for k, ids in scope["missing"].items())
            )
        rows = data["rows"]
        if len(rows) == 1 and number(rows[0].get(col)):
            actual = rows[0][col]
        else:
            reason = "Select one numeric result or aggregate a complete series."
    except ValueError as e:
        reason = str(e)
    if any("unreliable" in w for w in c.report.get("warnings", [])):
        reason = "Samples contradict windows. Refine event search."
    if (
        q.provider in ("planning", "resources", "rejections", "tasks", "delivery")
        and not c.schedule
    ):
        reason = "No schedule was evaluated."
    if q.provider == "changes" and not c.comparison:
        reason = "No baseline comparison."
    if q.provider == "campaign" and not c.batch:
        reason = "No campaign was evaluated."
    if q.provider == "campaign" and c.batch.get("failures"):
        reason = "Campaign has failed variants."
    if q.provider in c.model_results:
        selected_rows = [
            row
            for row in c.model_results[q.provider].rows
            if all(not ids or str(row.get(k)) in ids for k, ids in q.where.items())
        ]
        if not selected_rows or any(
            not row["complete"] or not row["completion_utc"] for row in selected_rows
        ):
            reason = "Incomplete delivery or missing completion evidence."
    if reason:
        actual = None
    row = (
        assess(m, actual)
        if isinstance(m, Requirement)
        else dict(name=m.name, actual=actual, direction=m.direction)
    )
    return dict(
        **row,
        unit=unit,
        provider=q.provider,
        field=m.field,
        reason=reason,
        **({"scope": scope} if q.where else {}),
    )


class Evaluation(Contract):
    study: Study
    case: Case


class Inputs(Contract):
    evidence: Evaluation


def evaluate(inputs: Inputs, _: NoParameters) -> Case:
    st, c = inputs.evidence.study, inputs.evidence.case
    checks = [measure(c, m) for m in st.requirements]
    goals = [measure(c, m) for m in st.objectives]
    values = {row["status"] for row in checks if row["mandatory"]}
    status = next((s for s in ("FAIL", "UNDETERMINED", "PASS") if s in values), "UNASSESSED")
    return c.model_copy(update=dict(checks=checks, objectives=goals, status=status))


ASSESS = Capability(
    "studio.requirements",
    "1",
    "Assess declared limits on stored physical evidence",
    Inputs,
    NoParameters,
    Case,
    evaluate,
    ("Native full-precision values. Inclusive bounds.",),
    ("Missing or contradictory evidence cannot establish compliance.",),
    ("docs/MISSION.md", "tests/test_decisions.py"),
    license_expression="Apache-2.0",
)


def estimate_study(study: Study, detail: Detail = "full") -> Row:
    from . import _preflight, campaign

    check_measurements(study)
    total = retained = size = pairs = variants = 0
    for s in study.designs.values():
        est = _preflight(s, study.analysis, detail=detail)
        total += est["estimated"]
        pairs += len(est["pairs"])
        retained += est["retained_samples"]
        size += est["estimated_sample_bytes"]
        if study.sweep:
            sweep = campaign(s, study.analysis, study.sweep, study.goal, True, detail=detail)
            total += sweep["estimated"]
            variants += len(sweep["runs"])
        if total > STUDY_LIMIT or retained > 200000:
            raise ValueError(
                "Study exceeds 6,000,000 evaluations or 200,000 retained samples. Reduce designs or variants, or use Summary."
            )
    omitted = [
        m.name
        for m in [*study.requirements, *study.objectives]
        if detail == "summary" and m.query.provider in {"samples", "state", "relative"}
    ]
    return dict(
        detail=detail,
        estimated=total,
        limit=STUDY_LIMIT,
        pair_count=pairs,
        variants=variants,
        retained_samples=retained,
        estimated_sample_bytes=size,
        unavailable=omitted,
    )


def replay_variant(case: Case, index: int) -> Study:
    rows = case.batch.get("runs", [])
    if not 0 <= index < len(rows) or "scenario" not in rows[index]:
        raise ValueError("Choose a variant with valid saved inputs")
    return Study(
        name=f"Replay variant {index}",
        analysis=case.batch["analysis"],
        goal=case.batch["goal"],
        designs={"Replay": Scenario.model_validate(rows[index]["scenario"])},
    )


def run_study(
    study: Study,
    cancel: Callable[[], bool] = lambda: False,
    *,
    detail: Detail = "full",
    progress: Progress = silent,
    models: ModelRegistry | None = None,
    _refine: bool = False,
) -> StudyResult:
    from . import campaign, plan, run_analysis
    from .reports import compare_runs
    from .state_data import sample_states

    study = Study.model_validate(study.model_dump())
    models = models or ModelRegistry()
    models.check(study.models)
    if not _refine:
        estimate_study(study, detail)
    cases: list[Case] = []
    ranks: dict[tuple[float, ...], list[str]] = {}
    for name, s in study.designs.items():
        if cancel():
            raise ValueError("Study cancelled")
        if _refine:
            from .verification import refined_analysis

            r = refined_analysis(s, study.analysis, cancel, progress, detail)
        else:
            r = run_analysis(s, study.analysis, cancel=cancel, progress=progress, detail=detail)
        schedule = (
            plan(r, study.goal, cancel=cancel, progress=progress)
            if s.engineering and s.engineering.requests
            else {}
        )
        if cancel():
            raise ValueError("Study cancelled")
        batch = (
            campaign(
                s,
                study.analysis,
                study.sweep,
                study.goal,
                cancel=cancel,
                progress=progress,
                detail=detail,
            )
            if study.sweep
            else {}
        )
        progress(dict(phase="Mission results", completed=len(cases), total=len(study.designs)))
        with execution(cancel, progress, 0):
            states, relative = sample_states(s, r) if detail == "full" else ([], [])
        raw = Case(
            model_results=calculate(models, study.models, s, schedule, cancel, progress),
            name=name,
            report=r,
            schedule=schedule,
            batch=batch,
            states=states,
            relative=relative,
            comparison=compare_runs(cases[0].report, r) if cases else {},
        )
        c = ASSESS.execute(Inputs(evidence=Evaluation(study=study, case=raw)), NoParameters())
        cases.append(c)
        if c.status == "PASS" and all(o["actual"] is not None for o in c.objectives):
            score = tuple(
                o["actual"] * (1 if o["direction"] == "min" else -1) for o in c.objectives
            )
            ranks.setdefault(score, []).append(name)
    if cancel():
        raise ValueError("Study cancelled")
    ranking = [ranks[k] for k in sorted(ranks)]
    conclusion = (
        (
            "Meets mandatory requirements"
            if len(cases) == 1
            else "Preferred feasible design"
            if ranking and len(ranking[0]) == 1
            else "Tied feasible designs"
        )
        + " — "
        + ", ".join(ranking[0])
        if ranking
        else "No rankable design. Check mandatory limits and missing evidence."
    )
    return StudyResult(
        version=study.version,
        study=study,
        cases=cases,
        ranking=ranking,
        created=datetime.now(UTC).isoformat(),
        conclusion=conclusion,
    )


def example_study(key: str) -> Study:
    if key == "image" or key.startswith("regional-"):
        from .demonstrations import fidelity_study

        return fidelity_study(key)
    a, b = example(key), example(key, True)
    meta = next(x for x in examples() if x["id"] == key)
    reqs = []
    panels = ["requirements", "windows", "timeline", "gaps"]
    sweep = None

    def add(
        name: str,
        field: str,
        limit: float,
        target: str = "",
        op: Any = ">=",
        provider: str = "coverage",
        stat: Any = "raw",
        minutes: bool = False,
        **kwargs: Any,
    ) -> None:
        q = DataQuery(
            provider=provider,
            field=field,
            where={"target": [target]} if target else kwargs.pop("where", {}),
            units={field: "min"} if minutes else {},
            statistic=stat,
            **kwargs,
        )
        reqs.append(Requirement(name=name, field=field, query=q, op=op, limit=limit))

    if key == "constellation35":
        add("Longest blackout", "longest_gap_seconds", 21600, "site_0", "<=")
        panels.insert(2, "union")
    elif key == "regional480":
        add("Delivered by midnight", "delivered_mb", 2880, provider="planning")
        add("Minimum reserve", "battery_wh", 4, provider="resources", stat="min")
        panels = [
            "requirements",
            "tasks",
            "delivery",
            "resources:battery_wh",
            "resources:storage_mb",
            "rejections",
        ]
    elif key == "robustness25":
        sweep = dict(
            seed=42,
            count=25,
            variables=[
                dict(path="facilities.site_0.minimum_elevation_deg", low=5.0, high=35.0),
                dict(
                    path=f"engineering.platforms.{next(iter(a.satellites))}.power.initial_wh",
                    low=6.0,
                    high=15.0,
                ),
                dict(path="engineering.sensors.link_0_0.radio.rate_mbps", low=0.5, high=8.0),
            ],
        )
        add(
            "Trials delivering five collections",
            "deliveries_complete",
            80,
            provider="campaign",
            stat="compliance_pct",
            threshold=5.0,
        )
        panels = [
            "requirements",
            "campaign:deliveries_complete",
            "delivery",
            "resources:battery_wh",
            "rejections",
        ]
    elif key == "network":
        add("Longest blackout", "longest_gap_seconds", 80, "surveyor", "<=", minutes=True)
        add("Coverage", "percent", 20, "surveyor")
        add("Combined access", "covered_seconds", 30, "surveyor", minutes=True)
        panels.insert(2, "union")
    elif key == "first":
        for k in ("coast", "surveyor"):
            add(k + " passes", "passes", 1, k)
    elif key in ("revisit", "vehicle"):
        add(
            "Longest blackout",
            "longest_gap_seconds",
            21600 if key == "revisit" else 5500,
            "coast" if key == "revisit" else "surveyor",
            "<=",
        )
    elif key == "crosslink":
        add("Relay coverage", "percent", 100, "relay")
    elif key in ("optical", "aircraft"):
        if key == "aircraft":
            add("Usable time", "covered_seconds", 9, "coast")
        add(
            "Worst observable sample spacing",
            "sample_m",
            75 if key == "optical" else 0.15,
            op="<=",
            provider="samples",
            stat="max",
            where={"observable": ["True"]},
        )
        panels.insert(1, "samples:sample_m")
    elif key in ("competing", "power", "storage", "delivery"):
        panels = [
            "requirements",
            "tasks",
            "resources:battery_wh",
            "resources:storage_mb",
            "delivery",
            "rejections",
        ]
        if key == "delivery":
            add("Delivered by deadline", "delivered_mb", 60, provider="planning")
        elif key == "competing":
            add("Scheduled priority", "priority_total", 2, provider="planning")
        else:
            add("Completed requests", "completed", 1, provider="planning")
            if key == "power":
                add("Battery reserve", "battery_wh", 4, provider="resources", stat="min")
            else:
                add(
                    "Peak storage utilization",
                    "storage_percent",
                    100,
                    op="<=",
                    provider="resources",
                    stat="max",
                )
    elif key == "campaign":
        sweep = dict(
            seed=42,
            count=8,
            variables=[dict(path="facilities.coast.minimum_elevation_deg", low=5.0, high=20.0)],
        )
        add(
            "Trials with at least 600 s",
            "coverage_s",
            50,
            provider="campaign",
            stat="compliance_pct",
            threshold=600.0,
        )
        panels.insert(1, "campaign:coverage_s")
    else:
        target, minimum = {
            "camera": ("coast", 60),
            "short": ("surveyor", 8),
            "mask": ("surveyor", 900),
            "agile": ("coast", 300),
            "horizon": ("surveyor", 900),
            "vessel": ("vessel", 450),
            "contact": ("rover", 300),
        }[key]
        add("Usable time", "covered_seconds", minimum, target)
        panels.append("samples:elevation_deg")
    panels.extend(
        {
            "agile": ["geometric", "samples:tracking_deg_s"],
            "optical": ["samples:width_m"],
            "aircraft": ["relative:range_m"],
            "horizon": ["samples:observer_mask_deg", "samples:elevation_margin_deg"],
            "vessel": ["relative:range_m"],
            "vehicle": ["relative:range_rate_mps"],
            "crosslink": ["samples:margin_earth_clearance_m", "links"],
            "contact": ["samples:range_km", "samples:link_margin_db"],
            "delivery": ["samples:link_margin_db", "links"],
            "storage": ["resources:storage_percent"],
        }.get(key, [])
    )
    first = reqs[0]
    goal = Objective(
        name=first.name,
        query=first.query,
        field=first.field,
        direction="min" if first.op == "<=" else "max",
    )
    if key == "revisit":
        goal = Objective(
            name="Contact",
            query=DataQuery(provider="coverage", where={"target": ["coast"]}),
            field="covered_seconds",
        )
    return Study(
        name=meta["title"],
        objective=meta["question"],
        example_id=key,
        change=meta["change"],
        designs={"Baseline": a}
        if key in {"robustness25", "regional480"}
        else {"Baseline": a, "Alternative": b},
        requirements=reqs,
        objectives=[goal],
        dashboard=DashboardTemplate(panels=panels),
        sweep=sweep,
    )
