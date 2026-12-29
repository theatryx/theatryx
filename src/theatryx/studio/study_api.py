"""Library-scoped immutable study snapshots and bounded provider previews."""

from __future__ import annotations

import gzip
import json
import sqlite3
import uuid
import zlib
from contextlib import closing
from importlib.resources import files
from threading import Event, Lock
from typing import TYPE_CHECKING

from .decisions import Study, StudyResult, example_study, run_study
from .exports import FORMATS, export_study
from .providers import DataQuery, Row, datasets, describe, query_data

if TYPE_CHECKING:
    from .server import Library


def summary(result: StudyResult, key: str) -> Row:
    cases = []
    for c in result.cases:
        ds = datasets(c)
        providers = []
        for k, rows in ds.items():
            desc = describe(k, rows).model_dump()
            desc["filters"] = {
                f: sorted({str(r[f]) for r in rows if f in r})
                for f in (
                    "platform",
                    "sensor",
                    "target",
                    "request",
                    "observable",
                    "limiting_constraint",
                )
                if f in desc["fields"]
            }
            providers.append(desc)
        cases.append(
            dict(
                name=c.name,
                checks=c.checks,
                objectives=c.objectives,
                status=c.status,
                providers=providers,
                coverage=ds["coverage"],
                totals=ds["planning"],
                changes=ds["changes"],
                modified=[r["field"] for r in c.comparison.get("engineering_changes", [])],
                warnings=c.report.get("warnings", []),
                inputs=c.report["result"]["input_sha256"],
                campaign=c.batch.get("summary", {}),
                failures=c.batch.get("failures", 0),
            )
        )
    return dict(
        id=key,
        created=result.created,
        study=result.study.model_dump(),
        cases=cases,
        ranking=result.ranking,
        conclusion=result.conclusion,
    )


def plot_data(result: StudyResult, names: list[str]) -> list[Row]:
    series = []
    for c in result.cases:
        data = datasets(c)
        charts = {}
        for name in names:
            provider, _, field = name.partition(":")
            rows = data.get(provider, [])
            if field:
                rows = [
                    {
                        k: r.get(k)
                        for k in ("platform", "time", "target", "sensor", "variant", field)
                    }
                    for r in rows
                    if r.get(field) is not None and (field != "sample_m" or r.get("observable"))
                ]
            stride = max(1, (len(rows) + 999) // 1000)
            charts[name] = dict(rows=rows[::stride], total=len(rows))
        series.append(charts)
    return series


_jobs: dict[str, Event] = {}
_lock = Lock()


def handle(lib: Library, op: str, data: Row) -> Row | tuple[str, bytes]:
    key = data.get("id", "")
    if op == "validate":
        return Study.model_validate(data["study"]).model_dump()
    if op in {"templates", "save"}:
        with closing(sqlite3.connect(lib.db)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS mission_templates(kind TEXT,name TEXT,data TEXT,PRIMARY KEY(kind,name))"
            )
            if op == "save":
                item = data["item"]
                name = item["name"].strip()
                if not 0 < len(name) <= 120:
                    raise ValueError("Name the template")
                if "query" in item:
                    kind = "query"
                    DataQuery.model_validate(item["query"])
                else:
                    from .decisions import DashboardTemplate

                    kind = "dashboard"
                    DashboardTemplate.model_validate(item["dashboard"])
                db.execute(
                    "INSERT OR REPLACE INTO mission_templates VALUES(?,?,?)",
                    (kind, name, json.dumps(item)),
                )
            return {
                "items": [
                    json.loads(r[0])
                    for r in db.execute("SELECT data FROM mission_templates ORDER BY name")
                ]
            }
    if op == "definition":
        return example_study(key).model_dump()
    if op == "preview":
        cache = json.loads(
            gzip.decompress(files(__package__).joinpath("previews.json.gz").read_bytes())
        )
        return dict(cache[key])
    if op == "sources":
        return dict(runs=lib.runs(), scenarios=lib.listing())
    if op == "source":
        return {"scenario": (lib.run(key) if data["kind"] == "run" else lib.open(key))["scenario"]}
    if op == "cancel":
        with _lock:
            if key in _jobs:
                _jobs[key].set()
        return {}
    with closing(sqlite3.connect(lib.db)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS studies(id TEXT PRIMARY KEY, name TEXT, created TEXT, data BLOB)"
        )
        if op == "list":
            db.row_factory = sqlite3.Row
            return {
                "items": [
                    dict(r)
                    for r in db.execute("SELECT id,name,created FROM studies ORDER BY created DESC")
                ]
            }
        if op == "run":
            study = Study.model_validate(data["study"])
            token = str(data.get("token", uuid.uuid4()))
            event = Event()
            with _lock:
                if token in _jobs or len(_jobs) >= 2:
                    raise ValueError("A study is already running. Retry after it finishes.")
                _jobs[token] = event
            try:
                result = run_study(study, event.is_set)
                key = uuid.uuid4().hex
                response = summary(result, key)
                raw = zlib.compress(result.model_dump_json().encode())
                if event.is_set():
                    raise ValueError("Study cancelled")
                db.execute(
                    "INSERT INTO studies VALUES (?,?,?,?)", (key, study.name, result.created, raw)
                )
                return response
            finally:
                with _lock:
                    _jobs.pop(token, None)
        row = db.execute("SELECT data FROM studies WHERE id=?", (key,)).fetchone()
        if row is None:
            raise ValueError("Unknown study snapshot")
    result = StudyResult.model_validate_json(zlib.decompress(row[0]))
    if op == "open":
        return summary(result, key)
    if op == "plots":
        panels = data["panels"]
        if not isinstance(panels, list) or len(panels) > 32:
            raise ValueError("Choose at most 32 panels")
        return {"plots": plot_data(result, panels)}
    index = int(data.get("case", 0))
    if not 0 <= index < len(result.cases):
        raise ValueError("Unknown design")
    case = result.cases[index]
    if op == "report":
        return case.report
    q = DataQuery.model_validate(data.get("query", {"provider": "coverage"}))
    if op == "query":
        output = query_data(case, q)
        start = max(0, int(data.get("offset", 0)))
        rows = output["rows"]
        output.update(total=len(rows), rows=rows[start : start + 100])
        return output
    if op == "export":
        fmt = data["format"]
        return FORMATS[fmt], export_study(result, fmt, q, index, data.get("y", ""))
    raise ValueError("Unknown study operation")
