"""Reproducible tables for trade studies, rendered by the mission export writers."""

import io
import json
import zipfile

from .exports import FORMATS, render_table
from .providers import DataQuery, Row, unit
from .trade_analysis import query_trade
from .trades import TradeResult

PROVIDERS = (
    "designs",
    "variables",
    "trials",
    "objectives",
    "requirements",
    "pareto",
    "sensitivity",
    "uncertainty",
    "convergence",
    "models",
)


def trade_units(result: TradeResult) -> dict[str, str]:
    units = {"compliance_pct": "%", "minimum_wh": "Wh", "peak_mb": "MB", "delivered_mb": "MB"}
    for a in result.study.axes:
        units[a.name] = a.unit
        units.update(dict.fromkeys(a.paths, a.unit))
    for u in result.study.uncertainty:
        units[u.path] = u.unit
    for t in result.trials:
        for m in t["checks"] + t["objectives"]:
            if m["unit"]:
                units[m["name"]] = m["unit"]
        for model in t.get("models", {}).values():
            for k, p in model["declaration"]["output"]["properties"].items():
                units[k] = p.get("unit", "")
    return units


def export_trade(
    result: TradeResult,
    fmt: str,
    provider: str = "designs",
    y: str = "",
    *,
    design: str = "",
    review: Row | None = None,
) -> bytes:
    from .decisions import measurement_warnings
    from .exports import changes
    from .insights import decision, decision_rows
    from .portable import manifest
    from .trades import digest

    if fmt not in FORMATS:
        raise ValueError("Unknown format")
    if fmt == "zip":
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("trade.json", result.model_dump_json())
            z.writestr("decision.json", json.dumps(decision(result, review)))
            z.writestr("definition.json", result.study.model_dump_json(indent=2))
            z.writestr("verification.json", json.dumps(result.verification))
            flag = "".join(
                " --enable-model " + m.identity.distribution for m in result.study.base.models
            )
            z.writestr(
                "README.txt",
                "Review and install trusted dependencies first. Choose a zero-based trial index.\n"
                + "theatryx trade replay trade.json --index 0 --out replay.json"
                + flag
                + "\n"
                + "theatryx trade verify trade.json --out checked.json"
                + flag
                + "\n",
            )
            for p in PROVIDERS:
                if query_trade(result, p):
                    z.writestr(p + ".csv", export_trade(result, "csv", p))
            z.writestr("report.html", export_trade(result, "html", review=review))
            manifest(z, result.fingerprint, result.verification["status"])
        return out.getvalue()
    rows = query_trade(result, provider)
    if design:
        rows = [r for r in rows if r.get("design", r.get("start")) == design]
    q = DataQuery(provider=provider)
    names = dict.fromkeys(k for r in rows for k in r)
    units = trade_units(result)

    def flat(v: object) -> object:
        return json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v

    data: Row = dict(
        rows=[{k: flat(r.get(k)) for k in names} for r in rows],
        query=q.model_dump(),
        case=result.study.base.name,
        study=result.study.base.name,
        provider=dict(name=provider),
        created=result.created,
        version="3",
        units={k: units.get(k, unit(k)) for k in names},
        fingerprint=result.fingerprint,
        selection=result.selection,
        verification=result.verification["status"],
        verification_scope=result.verification.get("scope", "No refinements"),
        definition_sha256=digest(result.study.model_dump()),
        changed_verdicts=changes(result.verification["rows"]),
        illustrative=bool(result.study.base.example_id)
        or any(u.illustrative for u in result.study.uncertainty),
        evidence_scope=provider + " / " + (design or "all designs"),
        issues=result.verification["issues"],
        warnings=measurement_warnings(result.study.base),
        assumptions=[u.model_dump() for u in result.study.uncertainty],
    )
    notes = [
        result.study.base.name,
        provider,
        result.created,
        "Verification " + data["verification"],
        result.fingerprint,
        "Engineer selection " + json.dumps(result.selection),
        json.dumps(data["assumptions"]),
    ]
    summary = [["Design", "Classification", "Passed", "Failed", "Unresolved"]] + [
        [d[k] for k in ("design", "classification", "passed", "failed", "unknown")]
        for d in result.designs
    ]
    if fmt in {"html", "pdf", "xlsx"}:
        from .exports import architecture_rows

        summary.extend(decision_rows(decision(result, review)))
        summary.extend(architecture_rows(result.study.base))
        for axis in result.study.axes:
            summary.append(
                [
                    "Controlled variable",
                    axis.name,
                    ", ".join(axis.paths),
                    str(axis.values),
                    axis.unit,
                ]
            )
        for u in result.study.uncertainty:
            summary.append(["Uncertainty", u.path, u.model_dump_json()])
    return render_table(data, fmt, q, y, summary, notes)
