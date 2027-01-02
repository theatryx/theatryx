"""Independent reference evidence and bounded convergence checks for immutable runs."""

from __future__ import annotations

from datetime import datetime, timedelta
from hashlib import sha256
from math import isfinite
from typing import Any, Literal, Self

from pydantic import model_validator

from ..contracts import Contract
from ..errors import MissionError
from .coverage import ranges
from .decisions import Study, StudyResult, check_measurements, run_study
from .execution import Cancel, Cancelled, Detail, Progress, never, silent
from .extensions import ModelRegistry
from .models import Interval, Scenario

Row = dict[str, Any]


def fingerprint(result: StudyResult) -> str:
    return sha256(result.model_dump_json().encode()).hexdigest()


class VerificationReport(Contract):
    version: Literal["1"] = "1"
    fingerprint: str
    status: Literal["verified", "inconclusive", "discrepancy", "unsupported"]
    recommendation: str | None
    issues: list[str]
    convergence: list[Row]
    references: list[Row]
    scope: list[str]
    environment: Row

    @model_validator(mode="after")
    def evidence(self) -> Self:
        if not self.convergence or len(self.convergence) > 40:
            raise ValueError("Invalid verification record count")
        for row in self.convergence:
            if (
                not {"design", "level", "checks", "status", "search_step_s", "pair_counts"}
                <= row.keys()
                or not isinstance(row["checks"], list)
                or not all(isinstance(c, dict) for c in row["checks"])
            ):
                raise ValueError("Incomplete convergence record")
        for row in self.references:
            if (
                not {"quantity", "residuals", "pass", "tolerance"} <= row.keys()
                or not isinstance(row["quantity"], str)
                or type(row["pass"]) is not bool
            ):
                raise ValueError("Incomplete reference record")
            if not isinstance(row["residuals"], list) or not all(
                isinstance(item, list)
                and len(item) == 2
                and all(type(v) in (int, float) and isfinite(v) for v in item)
                for item in row["residuals"]
            ):
                raise ValueError("Invalid residual sequence")
            if row["pass"] and any(abs(item[1]) > row["tolerance"] for item in row["residuals"]):
                raise ValueError("A residual exceeds the stated limit")
        if self.status == "verified" and (
            self.issues or any(not r["pass"] for r in self.references)
        ):
            raise ValueError("A failed comparison cannot verify a decision")
        if self.status != "verified" and self.recommendation:
            raise ValueError("Unverified recommendations are withheld")
        return self

    def applies_to(self, result: StudyResult) -> bool:
        if self.fingerprint != fingerprint(result):
            return False
        if self.status == "verified":
            expected = [(level, c.name) for level in (0, 1, 2) for c in result.cases]
            if [
                (r["level"], r["design"]) for r in self.convergence
            ] != expected or self.recommendation not in (None, result.conclusion):
                return False
        return True


def compare(quantity: str, a: Any, b: Any, tolerance: float, times: Any = None) -> Row:
    import numpy as np

    x, y = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if (
        x.shape != y.shape
        or not x.size
        or x.ndim != 1
        or not np.isfinite(x).all()
        or not np.isfinite(y).all()
        or not np.isfinite(tolerance)
        or tolerance < 0
    ):
        raise ValueError("Comparison requires matching nonempty finite series")
    delta = x - y
    i = int(np.argmax(abs(delta)))
    t = np.arange(len(x)) if times is None else np.asarray(times)
    if t.shape != x.shape or not np.isfinite(t).all():
        raise ValueError("Reference time grid mismatch")
    return {
        "quantity": quantity,
        "maximum": float(abs(delta[i])),
        "rms": float(np.sqrt(np.mean(delta**2))),
        "p95": float(np.percentile(abs(delta), 95)),
        "worst_s": float(t[i]),
        "tolerance": tolerance,
        "pass": bool(abs(delta[i]) <= tolerance),
        "count": len(x),
        "residuals": np.column_stack((t, delta)).tolist(),
    }


def refined_analysis(
    s: Scenario, key: str, cancel: Cancel, progress: Progress, detail: Detail
) -> Row:
    """Bound each geometry job, then reconstruct coverage before scheduling once."""
    from . import run_analysis

    try:
        return run_analysis(s, key, cancel=cancel, progress=progress, detail=detail)
    except MissionError as exc:
        if exc.code != "analysis_size" or detail != "summary":
            raise
    analysis = s.analyses[key]
    span = analysis.interval or s.interval
    merged: Row | None = None
    pairs: dict[str, Row] = {}
    steps = {}
    windows: dict[str, list[Interval] | None] = dict.fromkeys(analysis.targets)

    def batch(ids: list[str]) -> None:
        nonlocal merged
        data = s.model_dump()
        data["analyses"][key]["sensors"] = ids
        part = Scenario.model_validate(data)
        if not any(part.pairs(part.analyses[key])):
            return
        try:
            r = run_analysis(part, key, cancel=cancel, progress=progress, detail=detail)
        except MissionError as exc:
            if exc.code != "analysis_size" or len(ids) < 2:
                raise
            batch(ids[: len(ids) // 2])
            batch(ids[len(ids) // 2 :])
            return
        if merged is None:
            merged = r
        for k, pair in r["pairs"].items():
            step = r["result"]["steps"][k]
            i = f"pair_{len(pairs) + 1}"
            pairs[i] = pair
            steps[i] = step
            target = pair["target"]
            rows = windows[target] or []
            rows.extend(
                Interval(start=w["start"], end=w["end"])
                for w in step["output"]["windows"]
                if w["start"] != w["end"]
            )
            windows[target] = rows

    ids = analysis.sensors
    batch(ids[: len(ids) // 2])
    batch(ids[len(ids) // 2 :])
    if merged is None:
        raise ValueError("No refinable pairs")
    merged["pairs"] = pairs
    merged["result"]["steps"] = steps
    merged["scenario"] = s.model_dump()
    merged["coverage"]["steps"]["coverage"]["output"]["targets"] = {
        k: None if w is None else ranges(span, w).model_dump() for k, w in windows.items()
    }
    return merged


def convergence_rows(snapshot: StudyResult, level: int) -> list[Row]:
    rows = []
    for case in snapshot.cases:
        sc = snapshot.study.designs[case.name]
        settings = sc.analyses[snapshot.study.analysis].settings
        ledger = [x for series in case.schedule.get("resources", {}).values() for x in series]
        counts = {k: len(v["output"]["windows"]) for k, v in case.report["result"]["steps"].items()}
        rows.append(
            dict(
                design=case.name,
                level=level,
                **settings.model_dump(),
                status=case.status,
                rank=next((i + 1 for i, g in enumerate(snapshot.ranking) if case.name in g), None),
                windows=sum(counts.values()),
                pair_counts=counts,
                checks=[
                    {k: c.get(k) for k in ("name", "status", "margin", "unit", "mandatory")}
                    for c in case.checks
                ],
                delivered_mb=case.schedule.get("delivered_mb"),
                completed=[
                    k for k, v in case.schedule.get("deliveries", {}).items() if v["complete"]
                ],
                minimum_wh=min(
                    (r["battery_wh"] for r in ledger if r["battery_wh"] is not None), default=None
                ),
                peak_mb=max(
                    (r["storage_mb"] for r in ledger if r["storage_mb"] is not None), default=None
                ),
            )
        )
    return rows


def event_scope(minimum: float | None) -> str:
    if minimum is None:
        return (
            "No minimum event duration specified. Stable grids cannot exclude missed short events."
        )
    if type(minimum) not in (int, float) or not isfinite(minimum) or minimum <= 0:
        raise ValueError("Minimum event duration must be finite and positive in seconds.")
    return (
        f"Minimum event {minimum:g} s. Require nominal search spacing at most half this duration. "
        "This sampling check does not guarantee detection or timing accuracy."
    )


def event_risk(
    study: Study, name: str, counts: dict[str, int], pairs: dict[str, Row], minimum: float | None
) -> tuple[str, set[str]]:
    settings = study.designs[name].analyses[study.analysis].settings
    if minimum is not None:
        if settings.search_step_s > minimum / 2 or settings.tolerance_s > minimum / 2:
            return (
                f"Search {settings.search_step_s:g} s or tolerance {settings.tolerance_s:g} s "
                f"too coarse for {minimum:g} s events. Refine and rerun.",
                set(counts),
            )
        return "", set()
    empty = set()
    for measure in [*study.requirements, *study.objectives]:
        q = measure.query
        relevant = {
            k
            for k, pair in pairs.items()
            if all(
                not ids or key not in pair or str(pair[key]) in ids for key, ids in q.where.items()
            )
        }
        if relevant and not any(counts.get(k) for k in relevant):
            empty.update(relevant)
    if empty:
        return (
            "No contacts on the nominal grid for a decision. Specify the shortest relevant event and refine.",
            empty,
        )
    return "", set()


def probe_pairs(
    study: Study,
    pairs: dict[tuple[str, str], Row],
    cancel: Cancel,
    progress: Progress,
    minimum_event_s: float | None = None,
) -> list[str]:
    """Repeat only the affected sensor and target on staggered fine grids."""
    from . import run_analysis

    notes = []
    for (name, _), pair in pairs.items():
        original = study.designs[name]
        key = study.analysis
        a = original.analyses[key]
        span = a.interval or original.interval
        step = min(
            1.0, a.settings.search_step_s / 4, minimum_event_s / 2 if minimum_event_s else 1.0
        )
        label = f"{name} / {pair['sensor']} to {pair['target']}"
        if step < 1e-5 or span.seconds / step > 200000 or span.seconds <= step:
            notes.append(
                label
                + " / probe skipped (step or interval limit, 200000 steps per grid). Narrow the span."
            )
            continue
        counts = []
        for shift in (0.0, step / 2):
            data = original.model_dump()
            args = data["analyses"][key]
            args["sensors"] = [pair["sensor"]]
            args["targets"] = [pair["target"]]
            start = datetime.fromisoformat(span.start) + timedelta(seconds=shift)
            args["interval"] = {"start": start.isoformat().replace("+00:00", "Z"), "end": span.end}
            args["settings"].update(
                sample_step_s=step, search_step_s=step, tolerance_s=min(0.005, step / 10)
            )
            try:
                sc = Scenario.model_validate(data)
                run = run_analysis(sc, key, cancel=cancel, progress=progress, detail="summary")
            except (MissionError, ValueError) as exc:
                if isinstance(exc, Cancelled) or cancel():
                    raise
                notes.append(f"{label} / shifted probe unavailable. {exc}")
                break
            windows = run["result"]["steps"]["pair_1"]["output"]["windows"]
            counts.append([round(w["duration_s"], 3) for w in windows])
        if len(counts) < 2:
            continue
        notes.append(
            f"{label} / {step:g} s probes, offsets 0 and {step / 2:g} s. Counts {len(counts[0])} and {len(counts[1])}. First eight window durations (s) {counts[0][:8]} and {counts[1][:8]}."
        )
    return notes


def verify_study(
    result: StudyResult,
    *,
    stk: bool = False,
    minimum_event_s: float | None = None,
    models: ModelRegistry | None = None,
    cancel: Cancel = never,
    progress: Progress = silent,
) -> VerificationReport:
    import theatryx

    check_measurements(result.study)
    event_note = event_scope(minimum_event_s)
    base = convergence_rows(result, 0)
    rows = base.copy()
    issues = []
    refs: list[Row] = []
    scope = [
        event_note,
        "Numerical convergence of the selected designs only. No measured flight data.",
    ]
    status: Literal["verified", "unsupported", "inconclusive", "discrepancy"] = "verified"
    if result.study.sweep:
        issues.append("Replay a campaign variant as an individual study before verifying.")
        status = "unsupported"
    else:
        full = any(
            m.query.provider in ("samples", "state", "relative")
            for m in [*result.study.requirements, *result.study.objectives]
        )
        changes: set[tuple[str, str]] = set()
        for level in (1, 2):
            data = result.study.model_dump()
            for d in data["designs"].values():
                settings = d["analyses"][result.study.analysis]["settings"]
                for k in ("sample_step_s", "search_step_s", "tolerance_s"):
                    settings[k] = max(0.000001, settings[k] / 2**level)
            refined = Study.model_validate(data)
            try:
                outcome = run_study(
                    refined,
                    cancel,
                    detail="full" if full else "summary",
                    models=models,
                    progress=progress,
                    _refine=True,
                )
            except MissionError as err:
                if err.code != "analysis_size":
                    raise
                issues.append("Refinement exceeds retained data limits. Shorten the analysis.")
                status = "unsupported"
                break
            new = convergence_rows(outcome, level)
            rows.extend(new)
            for a, b in zip(base, new, strict=True):
                for pair, n in a["pair_counts"].items():
                    if b["pair_counts"].get(pair) != n:
                        changes.add((a["design"], pair))
                for k in ("pair_counts", "rank", "status", "completed"):
                    if a[k] != b[k]:
                        issues.append(f"{a['design']} · {k} changed at refinement {level}")
                if any(
                    x["mandatory"] and x["status"] != y["status"]
                    for x, y in zip(a["checks"], b["checks"], strict=True)
                ):
                    issues.append(
                        f"{a['design']} · mandatory verdict changed at refinement {level}"
                    )
            if issues:
                status = "inconclusive"
        by_name = {c.name: c.report["pairs"] for c in result.cases}
        for row in base:
            name = row["design"]
            risk, selected = event_risk(
                result.study, name, row["pair_counts"], by_name[name], minimum_event_s
            )
            if risk:
                issues.append(f"{name} · {risk}")
                if status == "verified":
                    status = "inconclusive"
                changes.update((name, pair) for pair in selected)
        if changes:
            probes = {(n, k): by_name[n][k] for n, k in sorted(changes)[:8]}
            scope.append(
                f"Diagnostic probes for {len(probes)} of {len(changes)} pairs. Rerun to change the decision."
            )
            scope.extend(probe_pairs(result.study, probes, cancel, progress, minimum_event_s))
        if any(x["status"] == "UNDETERMINED" for x in base):
            issues.append("Missing mandatory evidence")
            status = "inconclusive"
        if stk:
            from .stk_reference import reference

            refs, gaps = reference(result)
            scope.extend(gaps)
            if any(not row["pass"] for row in refs):
                status = "discrepancy"
                issues.append("STK comparison exceeds tolerance or event counts differ")
            elif not refs:
                status = "unsupported"
                issues.append("No comparable STK reference quantities")
    environment = result.cases[0].report["result"].get("environment", {})
    from .science import earth_data

    if not stk:
        scope.append("No STK comparison requested. Agreement here covers grid refinement only.")
    return VerificationReport(
        fingerprint=fingerprint(result),
        status=status,
        recommendation=result.conclusion if status == "verified" and result.ranking else None,
        issues=issues,
        convergence=rows,
        references=refs,
        scope=scope,
        environment={
            "minimum_event_s": minimum_event_s,
            "core": theatryx.__version__,
            "iers_b_sha256": earth_data()[1],
            "original": environment,
        },
    )
