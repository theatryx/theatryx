"""Explanations computed from retained evidence. No model activation or execution."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from ..contracts import Contract
from .decisions import Case, Requirement, StudyResult, measurement_warnings
from .providers import Row, datasets, number
from .trades import TradeResult
from .verification import fingerprint


class Experiment(Contract):
    source: str
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    requirement: str
    action: str
    evidence: str = Field(max_length=2000)
    design: str
    outcome: Literal["evaluated", "retained", "rejected"] = "evaluated"


class Review(Contract):
    experiment: Experiment | None = None
    version: Literal["1"] = "1"
    baseline: str = Field(min_length=1)
    trial: int | None = Field(None, strict=True, ge=0)
    candidate: str | None = None
    reason: str = Field("", max_length=2000)


def validate_review(result: StudyResult | TradeResult, raw: Row) -> Row:
    review = Review.model_validate(raw)
    if isinstance(result, TradeResult):
        i = review.trial
        if (
            i is None
            or i >= len(result.trials)
            or result.trials[i]["design"] != review.baseline
            or review.candidate is not None
            or review.experiment is not None
            or review.reason
        ):
            raise ValueError(
                "Pin a recorded trial of this design. Use Save selection for a trade decision."
            )
    else:
        if review.experiment and (
            review.experiment.design not in result.study.designs
            or review.experiment.source not in result.study.designs
            or review.experiment.source == review.experiment.design
        ):
            raise ValueError("Keep the experiment and its original design.")
        if review.trial is not None or review.baseline not in result.study.designs:
            raise ValueError("Choose a design from this snapshot.")
        if review.candidate is not None and review.candidate not in result.study.designs:
            raise ValueError("Unknown candidate.")
        if bool(review.candidate) != bool(review.reason.strip()):
            raise ValueError("Select a design and record a rationale together.")
    return review.model_dump(exclude_none=True)


def review_for(
    db_path: Path, key: str, result: StudyResult | TradeResult, value: Row | None = None
) -> Row:
    """Review annotations stay separate from the immutable result and its fingerprint."""
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS design_reviews(id TEXT PRIMARY KEY, data TEXT)")
        if value is not None:
            review = validate_review(result, value)
            db.execute(
                "INSERT OR REPLACE INTO design_reviews VALUES (?,?)", (key, json.dumps(review))
            )
            return review
        row = db.execute("SELECT data FROM design_reviews WHERE id=?", (key,)).fetchone()
    if row:
        return validate_review(result, json.loads(row[0]))
    return {}


def _gap(ds: dict[str, list[Row]], targets: set[str], span: Row) -> str:
    gaps = [r for r in ds["gaps"] if not targets or r["target"] in targets]
    if not gaps:
        return "No retained gap in this scope."
    g = max(gaps, key=lambda x: x["duration_s"])
    text = [
        f"Longest recorded gap for {g['target']} · {g['start']} to {g['end']} UTC ({g['duration_s'] / 60:.3f} min)."
    ]
    for label, edge, side in (("Previous", "start", "end"), ("Next", "end", "start")):
        contact = next(
            (w for w in ds["union"] if w["target"] == g["target"] and w[side] == g[edge]), None
        )
        if contact:
            text.append(f"{label} contact · {contact['start']} to {contact['end']} UTC.")
        elif span[edge] == g[edge]:
            text.append(f"Study {edge} boundary.")
        else:
            text.append(f"{label} contact not retained.")
    return " ".join(text)


def diagnostics(
    result: StudyResult, c: Case, data: dict[str, list[Row]] | None = None
) -> list[Row]:
    spec = result.study
    doc = spec.designs[c.name]
    analysis = doc.analyses[spec.analysis]
    ds = data if data is not None else datasets(c)
    pairs = list(c.report["pairs"].values())
    findings = []
    for row in c.checks:
        rule = next((x for x in spec.requirements if x.name == row["name"]), None)
        where = rule.query.where if rule else {}
        provider, field = row["provider"], row["field"]
        focus = spec.analysis
        evidence = []
        suggestion = "Check the measurement scope and compare one changed setting."
        sensors = [
            p["sensor"]
            for p in pairs
            if all(not where.get(k) or p[k] in where[k] for k in ("sensor", "target"))
        ]
        if row["reason"]:
            evidence.append(row["reason"])
            suggestion = "Review the selected objects and provider. Run in Full if the required data is absent."
        elif provider in {"coverage", "gaps", "windows", "geometric"}:
            if rule and (
                rule.query.start
                or rule.query.end
                or where.get("sensor")
                or provider in {"windows", "geometric"}
            ):
                evidence.append(
                    "Review the filtered event rows. Network-wide gaps may have different scope."
                )
            else:
                evidence.append(
                    _gap(
                        ds,
                        set(where.get("target", [])),
                        (analysis.interval or doc.interval).model_dump(mode="json"),
                    )
                )
            evidence.append(
                "Evaluated sensors in scope · " + (", ".join(sorted(set(sensors))) or "none")
            )
            inactive = [
                k
                for k, s in doc.sensors.items()
                if k not in analysis.sensors
                and any(
                    t != s.platform
                    and (not s.target or s.target == t)
                    and (doc.engineering or (s.platform in doc.satellites) != (t in doc.satellites))
                    for t in (where.get("target") or analysis.targets)
                )
            ]
            if inactive:
                suggestion = f"Test selecting {inactive[0]} in this analysis. Compare the new gaps and overlap."
            elif sensors:
                focus = sensors[0]
                suggestion = "Test a change to one sensor's pointing limits. Check the search resolution for short contacts."
            if not any(
                r["sensor"] in sensors
                and (not where.get("target") or r["target"] in where["target"])
                for r in ds["windows"]
            ):
                evidence.append(
                    "No detected windows. Absence of detections is sensitive to the search grid."
                )
        elif provider == "resources":
            resources = [
                v
                for v in ds["resources"]
                if number(v.get(field))
                and (not where.get("platform") or v["platform"] in where["platform"])
            ]
            if resources:
                low = field == "battery_wh"
                bound = (min if low else max)(resources, key=lambda v: v[field])
                focus = bound["platform"]
                evidence.append(
                    f"{focus} · {'minimum' if low else 'maximum'} recorded {field} {bound[field]:.6g} at {bound['time']} UTC."
                )
                suggestion = (
                    "Test more battery capacity or reduce scheduled load."
                    if low
                    else "Test storage capacity or an earlier downlink."
                )
        elif provider == "samples":
            samples = [
                r
                for r in ds["samples"]
                if all(not ids or str(r.get(k)) in ids for k, ids in where.items())
                and number(r.get(field))
            ]
            if samples:
                point = (min if rule and rule.query.statistic == "min" else max)(
                    samples, key=lambda r: r[field]
                )
                focus = point["sensor"]
                evidence.append(
                    f"{focus} → {point['target']} · sample at {point['time']} UTC · recorded limiting constraint {point.get('limiting_constraint') or 'unavailable'}."
                )
            suggestion = (
                "Inspect the sample geometry and test one pointing or field-of-view change."
            )
        elif provider in {"planning", "rejections", "tasks", "delivery"} or provider.startswith(
            "model."
        ):
            rejected = [
                r
                for r in ds["rejections"]
                if not where.get("request") or r["request"] in where["request"]
            ]
            for item in rejected[:3]:
                evidence.append(f"Planner · {item['request']} · {item['reason']}")
            if len(rejected) > 3:
                evidence.append(f"{len(rejected) - 3} more rejections in Resources.")
            reqs = doc.engineering.requests if doc.engineering else {}
            request = next((reqs[r["request"]] for r in rejected if r["request"] in reqs), None)
            if not request:
                request = next(
                    (
                        v
                        for k, v in reqs.items()
                        if not where.get("request") or k in where["request"]
                    ),
                    None,
                )
            delivery = provider.startswith("model.") or provider == "delivery" or "deliver" in field
            if request:
                focus = (request.transfer_via if delivery else None) or request.sensor
                evidence.append(
                    f"Inspect {request.sensor} → {request.target}"
                    + (f" via {request.transfer_via}" if request.transfer_via else "")
                )
            if delivery:
                for job in ds["delivery"]:
                    if where.get("request") and job["request"] not in where["request"]:
                        continue
                    completion = job.get("completion_utc") if job["complete"] else "incomplete"
                    evidence.append(
                        f"{job['request']} · completion {completion} · deadline {job.get('deadline') or 'not set'}."
                    )
                    break
                evidence.append(
                    f"Schedule total · {c.schedule.get('delivered_mb', 'unknown')} MB delivered."
                )
                suggestion = (
                    "Compare a higher downlink rate or a shorter processing time, one at a time."
                )
            else:
                suggestion = (
                    "Inspect request priority and resource conflicts. Test a different schedule."
                )
            if provider.startswith("model."):
                for model_row in ds.get(provider, [])[:2]:
                    evidence.append(
                        "Recorded model output · " + json.dumps(model_row, ensure_ascii=False)[:500]
                    )
        elif provider == "campaign":
            evidence.append(
                f"{len(c.batch.get('runs', []))} trials · {c.batch.get('failures', 0)} calculation failures."
            )
            suggestion = "Inspect failed draws and repeat with one input changed and the same seed."
        if not evidence:
            evidence.append(
                "No specific binding constraint was retained. Inspect the provider evidence."
            )
        findings.append(dict(evidence=" ".join(evidence), experiment=suggestion, focus=focus))
    return findings


def impact(result: StudyResult, before: Case, after: Case) -> list[Row]:
    """Match checks against the common measure definition, even with reordered rows."""
    spec = result.study
    left, right = spec.designs[before.name], spec.designs[after.name]
    a, b = left.analyses[spec.analysis], right.analyses[spec.analysis]
    same = (
        left.model_version == right.model_version
        and (a.interval or left.interval) == (b.interval or right.interval)
        and a.settings == b.settings
        and set(a.targets) == set(b.targets)
        and before.report.get("detail") == after.report.get("detail")
    )
    rows = []
    for rule in spec.requirements:

        def match(c: Case, rule: Requirement = rule) -> Row:
            hits = [
                r
                for r in c.checks
                if (r.get("name"), r.get("provider"), r.get("field"))
                == (rule.name, rule.query.provider, rule.field)
            ]
            return hits[0] if len(hits) == 1 else {}

        base, current = match(before), match(after)
        x, y = base.get("actual"), current.get("actual")
        consistent = all(
            base.get(k) == current.get(k) for k in ("op", "limit", "upper", "unit", "mandatory")
        )
        consistent = consistent and base.get("scope", {}).get("requested") == current.get(
            "scope", {}
        ).get("requested")
        ok = (
            same
            and consistent
            and all(number(v) for v in (x, y, base.get("margin"), current.get("margin")))
        )
        change = float(current["actual"]) - float(base["actual"]) if ok else None
        effect = "Unavailable or different scope, settings or units"
        if ok:
            margin = current["margin"] - base["margin"]
            effect = "Improved" if margin > 0 else "Worse" if margin < 0 else "Unchanged margin"
        rows.append(
            dict(
                name=rule.name,
                unit=current.get("unit", ""),
                before=x,
                after=y,
                change=change,
                effect=effect,
                margin=current.get("margin"),
                status=current.get("status", "UNDETERMINED"),
            )
        )

    def add(
        label: str, unit: str, old: Any, new: Any, compatible: bool, direction: str = ""
    ) -> None:
        delta = new - old if compatible and number(old) and number(new) else None
        effect = "Unavailable or different scope, settings or units"
        if delta is not None:
            effect = "Secondary measure"
            if direction:
                effect = (
                    "Unchanged"
                    if not delta
                    else "Improved"
                    if (delta > 0) == (direction == "max")
                    else "Worse"
                )
        rows.append(
            dict(
                name=label,
                unit=unit,
                before=old,
                after=new,
                change=delta,
                effect=effect,
                margin=None,
                status="—",
            )
        )

    for obj in after.objectives:
        if any(q.name == obj["name"] and q.field == obj["field"] for q in spec.requirements):
            continue
        prior = next(
            (
                v
                for v in before.objectives
                if all(
                    v.get(k) == obj.get(k)
                    for k in ("name", "provider", "field", "direction", "unit")
                )
            ),
            {},
        )
        add(
            obj["name"],
            obj["unit"],
            prior.get("actual"),
            obj.get("actual"),
            same and bool(prior),
            obj["direction"],
        )
    old_targets = before.report["coverage"]["steps"]["coverage"]["output"]["targets"]
    new_targets = after.report["coverage"]["steps"]["coverage"]["output"]["targets"]
    for target in sorted(set(old_targets) | set(new_targets)):
        old, new = old_targets.get(target), new_targets.get(target)
        add(
            target + " · passes",
            "count",
            len(old["covered"]) if old else None,
            len(new["covered"]) if new else None,
            same,
        )
        for field, label in (("covered_seconds", "access"), ("longest_gap_seconds", "longest gap")):
            if any(
                q.field == field and q.query.where.get("target") == [target]
                for q in spec.requirements
            ):
                continue
            add(
                target + " · " + label,
                "min",
                old[field] / 60 if old and number(old[field]) else None,
                new[field] / 60 if new and number(new[field]) else None,
                same,
            )
    return rows


def _trade_comparison(result: TradeResult, note: Row) -> list[Row]:
    from .trade_exports import trade_units

    if not note:
        return []
    spec = result.study
    units = trade_units(result)
    baseline = next(d for d in result.designs if d["design"] == note["baseline"])
    rows = []
    axes = [axis.name for axis in spec.axes]
    measures = list(
        dict.fromkeys(
            [
                "compliance_pct",
                *axes,
                *[m.name for m in (*spec.base.requirements, *spec.base.objectives)],
            ]
        )
    )
    for variant in result.designs:
        if variant == baseline:
            continue
        a, b = (spec.base.designs[x["architecture"]] for x in (baseline, variant))
        same = (
            a.model_version == b.model_version
            and a.analyses[spec.base.analysis].settings == b.analyses[spec.base.analysis].settings
            and set(a.analyses[spec.base.analysis].targets)
            == set(b.analyses[spec.base.analysis].targets)
        )
        for key in measures:
            x, y = baseline.get(key), variant.get(key)
            delta = variant[key] - baseline[key] if same and number(x) and number(y) else None
            goal = spec.goals.get(key)
            label = (
                "Input"
                if key in axes
                else "Joint compliance"
                if key == "compliance_pct"
                else "Median"
            )
            effect = "Unavailable or different scope"
            if delta is not None:
                effect = label + (" · " + goal + " goal" if goal else "")
            rows.append(
                dict(
                    baseline=baseline["design"],
                    design=variant["design"],
                    name=key,
                    unit=units.get(key, ""),
                    before=x,
                    after=y,
                    change=delta,
                    effect=effect,
                    margin=None,
                    status=variant["classification"],
                )
            )
    return rows


def decision(
    result: StudyResult | TradeResult, review: Row | None, report: Row | None = None
) -> Row:
    """Portable annotations and a concise interpretation outside the calculation snapshot."""
    note = validate_review(result, review) if review else {}
    if isinstance(result, TradeResult):
        spec = result.study.base
        identity = result.fingerprint
        report = result.verification
        selected = result.selection or {}
        feasible = [d["design"] for d in result.designs if d["classification"] == "Pareto optimal"]
        findings = [
            dict(
                design=t["design"],
                trial=t["index"],
                evidence=" ".join(
                    [
                        str(t.get("error") or t.get("rejections") or ""),
                        *[
                            f"{m['name']} · {m.get('actual')} {m['unit']} · {m['op']} {m['limit']} · margin {m.get('margin')} {m['unit']} · {m['status']} {m.get('reason', '')}"
                            for m in t["checks"]
                            if m["status"] != "PASS"
                        ],
                    ]
                ).strip()
                or "Replay the trial to inspect the retained evidence.",
                requirement=", ".join(m["name"] for m in t["checks"] if m["status"] != "PASS"),
            )
            for t in result.trials
            if t["status"] != "PASS"
        ]
        comparisons = _trade_comparison(result, note)
        rationale = [
            f"{d['design']} · {d['classification']} · {d['passed']} of {result.study.count} passed · {d['unknown']} unresolved"
            + (f" · dominated by {d['dominated_by']}" if d.get("dominated_by") else "")
            for d in result.designs
        ]
        rationale.insert(
            0,
            f"Joint threshold {result.study.compliance_pct:g}% · goals {json.dumps(result.study.goals)}",
        )
    else:
        spec = result.study
        identity = fingerprint(result)
        selected = (
            dict(design=note["candidate"], reason=note["reason"]) if note.get("candidate") else {}
        )
        feasible = [c.name for c in result.cases if c.status == "PASS"]
        rationale = [
            f"{c.name} · {c.status} · "
            + ", ".join(
                f"{m['name']} margin {m.get('margin')} {m['unit']}"
                for m in c.checks
                if m["mandatory"]
            )
            for c in result.cases
        ]
        findings = []
        comparisons = []
        baseline = next(
            c for c in result.cases if c.name == note.get("baseline", result.cases[0].name)
        )
        for c in result.cases:
            if c != baseline:
                comparisons.extend(
                    dict(design=c.name, baseline=baseline.name, **x)
                    for x in impact(result, baseline, c)
                )
            for m, d in zip(c.checks, diagnostics(result, c), strict=True):
                if m["status"] != "PASS":
                    findings.append(dict(design=c.name, requirement=m["name"], **d))
    report = report or {}
    status = report.get("status", "provisional")
    return dict(
        version="1",
        fingerprint=identity,
        review=note,
        question=spec.objective or spec.name,
        selection=selected,
        verification=status,
        issues=report.get("issues", []),
        rationale=rationale,
        references=len(report.get("references", [])),
        uncertainty=(
            f"{result.study.count} draws per design"
            if result.study.uncertainty
            else "No sampled uncertainty"
        )
        if isinstance(result, TradeResult)
        else (
            "Campaign variants · " + str(sum(len(c.batch.get("runs", [])) for c in result.cases))
            if spec.sweep
            else "No sampled uncertainty"
        ),
        eligible=feasible,
        guidance="Review feasible options on the tested grids."
        if status == "verified" and feasible and not measurement_warnings(spec)
        else "Recommendation withheld. Inspect unresolved evidence or mandatory limits.",
        findings=findings,
        comparisons=comparisons,
    )


def decision_rows(data: Row) -> list[list[Any]]:
    note = data["review"]
    rows: list[list[Any]] = [
        ["Decision summary", data["question"], data["verification"], data["guidance"]],
        ["Baseline", note.get("baseline", "Default reference"), "Trial", note.get("trial")],
        ["Engineer selection", json.dumps(data["selection"], ensure_ascii=False)],
        ["Nominal feasible or Pareto options", ", ".join(data["eligible"]) or "None recorded"],
        [
            "Evidence",
            "Numerical checks establish stability on tested grids only. Review applicability separately.",
        ],
    ]
    rows.extend(
        [
            ["Uncertainty", data["uncertainty"]],
            ["Independent reference comparisons attached", data["references"]],
        ]
    )
    if note.get("experiment"):
        rows.append(["Experiment origin", json.dumps(note["experiment"], ensure_ascii=False)])
    rows.extend(["Decision basis", s] for s in data["rationale"])
    rows.extend(["Verification issue", str(s)] for s in data["issues"])
    if data["comparisons"]:
        rows.append(
            [
                "Baseline",
                "Design",
                "Measure",
                "Unit",
                "Before",
                "After",
                "Change",
                "Effect",
                "Margin",
                "Status",
            ]
        )
    for entry in data["comparisons"][:200]:
        rows.append(
            [
                entry[k]
                for k in (
                    "baseline",
                    "design",
                    "name",
                    "unit",
                    "before",
                    "after",
                    "change",
                    "effect",
                    "margin",
                    "status",
                )
            ]
        )
    if len(data["comparisons"]) > 200:
        rows.append(["Additional comparisons", "See decision.json in the evidence ZIP."])
    for item in data["findings"][:100]:
        rows.append(
            [
                item.get("design"),
                item.get("trial"),
                item["requirement"],
                item["evidence"],
                item.get("experiment", ""),
            ]
        )
    if len(data["findings"]) > 100:
        rows.append(["Additional findings", "See decision.json in the evidence ZIP."])
    return rows
