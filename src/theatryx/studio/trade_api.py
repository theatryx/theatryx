"""Studio operations for bounded, immutable trades in the local library."""

from __future__ import annotations

import sqlite3
import uuid
import zlib
from contextlib import closing
from typing import TYPE_CHECKING

from .decisions import Study
from .exports import FORMATS
from .insights import review_for
from .providers import Row
from .study_api import active_job
from .trade_analysis import compare_trade, query_trade, trade_example, verify_trade
from .trade_exports import PROVIDERS, export_trade, trade_units
from .trades import TradeResult, TradeStudy, fields, preview_trade, replay_trade, run_trade

if TYPE_CHECKING:
    from .server import Library


def _display(result: TradeResult, key: str) -> Row:
    report = result.verification
    from .decisions import measurement_warnings

    return dict(
        id=key,
        warnings=measurement_warnings(result.study.base),
        study=result.study.model_dump(),
        created=result.created,
        designs=result.designs,
        verification=dict(
            status=report["status"],
            issues=report["issues"],
            scope=report.get("scope", ""),
            minimum_event_s=report.get("minimum_event_s"),
        ),
        trials=query_trade(result, "trials"),
        selection=result.selection,
        providers=PROVIDERS,
        units=trade_units(result),
        fingerprint=result.fingerprint,
    )


def handle_trade(lib: Library, op: str, data: Row) -> Row | tuple[str, bytes]:
    if op == "example":
        return trade_example(data["example"], lib.models).model_dump()
    if op == "fields":
        return fields(Study.model_validate(data["base"]), lib.models)
    if op == "validate":
        spec = TradeStudy.model_validate(data["study"])
        available = fields(spec.base, lib.models)
        paths = [p for a in spec.axes for p in a.paths] + [u.path for u in spec.uncertainty]
        for path in paths:
            if path not in available:
                raise ValueError(f"Review the controlled field {path} before changing this design")
        return {"valid": True}
    if op == "preview":
        return preview_trade(TradeStudy.model_validate(data["study"]), models=lib.models)
    with closing(sqlite3.connect(lib.db)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS trades(id TEXT PRIMARY KEY,name TEXT,created TEXT,data BLOB)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS trade_history(id TEXT PRIMARY KEY, parent TEXT, summary TEXT, fingerprint TEXT)"
        )
        if op == "list":
            db.row_factory = sqlite3.Row
            return {
                "items": [
                    dict(r)
                    for r in db.execute(
                        "SELECT t.id,t.name,t.created,h.parent,h.summary,h.fingerprint FROM trades t LEFT JOIN trade_history h ON t.id=h.id ORDER BY t.rowid DESC"
                    )
                ]
            }
        with active_job(data) as job:
            if op == "run":
                spec = TradeStudy.model_validate(data["study"])
                check = preview_trade(spec, models=lib.models, cancel=job.event.is_set)
                if check["definition_sha256"] != data.get("preview"):
                    raise ValueError("Preview this design space before running")
                result = run_trade(
                    spec, models=lib.models, progress=job.progress, cancel=job.event.is_set
                )
            elif op == "import":
                result = TradeResult.model_validate_json(data["snapshot"])
            else:
                key = data["id"]
                entry = db.execute("SELECT data FROM trades WHERE id=?", (key,)).fetchone()
                if not entry:
                    raise ValueError("Unknown trade snapshot")
                result = TradeResult.model_validate_json(zlib.decompress(entry[0]))
                if op == "review":
                    return review_for(lib.db, key, result, data["review"])
                if op == "open":
                    return dict(_display(result, key), review=review_for(lib.db, key, result))
                if op == "architecture":
                    from .trades import trial_study

                    index = data["index"]
                    study = trial_study(result, index)
                    row = result.trials[index]
                    return dict(
                        study=study.model_dump(),
                        index=index,
                        inputs=row["inputs"],
                        input_sha256=row["input_sha256"],
                        architecture=row["architecture"],
                    )
                if op == "snapshot":
                    return "application/json", result.model_dump_json().encode()
                if op == "data":
                    return {"rows": query_trade(result, data["provider"])}
                if op == "export":
                    fmt = data["format"]
                    blob = export_trade(
                        result,
                        fmt,
                        data["provider"],
                        data.get("y", ""),
                        design=data.get("design", ""),
                        review=review_for(lib.db, key, result),
                    )
                    return FORMATS[fmt], blob
                if op == "verify":
                    result = verify_trade(
                        result,
                        minimum_event_s=data.get("minimum_event_s"),
                        models=lib.models,
                        cancel=job.event.is_set,
                        progress=job.progress,
                    )
                elif op == "compare":
                    result = compare_trade(
                        result,
                        limits=data.get("limits"),
                        compliance_pct=data.get("compliance_pct"),
                        goals=data.get("goals"),
                        selection=data.get("selection"),
                    )
                elif op == "replay":
                    from .study_api import summary

                    saved = replay_trade(
                        result,
                        data["index"],
                        models=lib.models,
                        detail=data["detail"],
                        cancel=job.event.is_set,
                    )
                    job.check()
                    uid = uuid.uuid4().hex
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS studies(id TEXT PRIMARY KEY,name TEXT,created TEXT,data BLOB)"
                    )
                    db.execute(
                        "INSERT INTO studies VALUES(?,?,?,?)",
                        (
                            uid,
                            saved.study.name + " · trial " + str(data["index"]),
                            saved.created,
                            zlib.compress(saved.model_dump_json().encode()),
                        ),
                    )
                    return summary(saved, uid)
                else:
                    raise ValueError("Unknown trade operation")
            job.check()
            uid = uuid.uuid4().hex
            display = _display(result, uid)
            if op in ("verify", "compare"):
                pin = review_for(lib.db, key, result)
                if pin:
                    display["review"] = review_for(lib.db, uid, result, pin)
            raw = zlib.compress(result.model_dump_json().encode())
            job.check()
            db.execute(
                "INSERT INTO trades VALUES(?,?,?,?)",
                (uid, result.study.base.name, result.created, raw),
            )
            change = {
                "run": "Original",
                "verify": "Verification",
                "import": "Imported",
                "compare": "Reassessed",
            }[op]
            if data.get("selection"):
                change = "Choice recorded · " + data["selection"]["design"]
            elif op == "compare":
                units = trade_units(result)
                changed = [f"{k} {v} {units.get(k, '')}" for k, v in data.get("limits", {}).items()]
                if data.get("compliance_pct") is not None:
                    changed.append(f"joint {data['compliance_pct']}%")
                change += " · " + ", ".join(changed)
            pareto = sum(d["classification"] == "Pareto optimal" for d in result.designs)
            label = f"{change} · {pareto} Pareto · {result.verification['status']}"
            db.execute(
                "INSERT INTO trade_history VALUES(?,?,?,?)",
                (
                    uid,
                    data.get("id") if op in ("compare", "verify") else None,
                    label,
                    result.fingerprint,
                ),
            )
            return display
