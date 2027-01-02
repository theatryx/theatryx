"""Library-scoped immutable study snapshots and bounded provider previews."""

from __future__ import annotations

import gzip
import json
import sqlite3
import uuid
import zlib
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from importlib.resources import files
from threading import Event, Lock
from time import monotonic
from typing import TYPE_CHECKING

from .decisions import Study, StudyResult, estimate_study, example_study, replay_variant, run_study
from .exports import FORMATS, export_study
from .insights import diagnostics, impact, review_for
from .providers import DataQuery, Row, datasets, describe, query_data

if TYPE_CHECKING:
    from .server import Library


def summary(result: StudyResult, key: str) -> Row:
    cases = []
    for c in result.cases:
        ds = datasets(c)
        providers = []
        for k, rows in ds.items():
            desc = describe(k, rows, c).model_dump()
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
                detail=c.report.get("detail", "full"),
                trials=[
                    dict(index=r["index"], error=r.get("error"), metrics=r.get("metrics", {}))
                    for r in c.batch.get("runs", [])
                ],
                **(
                    {
                        "model_results": {
                            k: v.model_dump(exclude={"inputs", "environment"})
                            for k, v in c.model_results.items()
                        }
                    }
                    if c.model_results
                    else {}
                ),
                **(
                    dict(
                        diagnostics=diagnostics(result, c, ds),
                        evaluated=list(c.report["pairs"].values()),
                    )
                    if key
                    else {}
                ),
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
    from .decisions import measurement_warnings

    return dict(
        id=key,
        warnings=measurement_warnings(result.study),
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
                        for k in (
                            "platform",
                            "time",
                            "target",
                            "sensor",
                            "variant",
                            *(("request",) if provider in c.model_results else ()),
                            field,
                        )
                    }
                    for r in rows
                    if r.get(field) is not None and (field != "sample_m" or r.get("observable"))
                ]
            stride = max(1, (len(rows) + 999) // 1000)
            charts[name] = dict(rows=rows[::stride], total=len(rows))
        series.append(charts)
    return series


@dataclass
class Job:
    event: Event = field(default_factory=Event)
    start: float = field(default_factory=monotonic)
    status: Row = field(default_factory=lambda: dict(phase="Preflight", completed=0, total=1))

    def progress(self, update: Row) -> None:
        self.status = update

    def check(self) -> None:
        if self.event.is_set():
            raise ValueError("Study cancelled")


_jobs: dict[str, Job] = {}
_lock = Lock()


@contextmanager
def active_job(data: Row) -> Iterator[Job]:
    token = str(data.get("token", uuid.uuid4()))
    task = Job()
    with _lock:
        if token in _jobs or len(_jobs) >= 2:
            raise ValueError("A study is already running. Retry after it finishes.")
        _jobs[token] = task
    try:
        yield task
    finally:
        with _lock:
            _jobs.pop(token, None)


def handle(lib: Library, op: str, data: Row) -> Row | tuple[str, bytes]:
    key = data.get("id", "")
    if op == "bulk":
        from .equipment import handle_equipment
        from .exploration import bulk

        profile = (
            handle_equipment(lib, "get", data["profile"])
            if data.get("field") == "profile"
            else None
        )
        return bulk(data, profile)
    if op.startswith("equipment/"):
        from .equipment import handle_equipment

        return handle_equipment(lib, op.removeprefix("equipment/"), data)
    if op.startswith("draft/"):
        with closing(sqlite3.connect(lib.db)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute(
                "CREATE TABLE IF NOT EXISTS work_drafts(id TEXT PRIMARY KEY, kind TEXT, name TEXT, seq INTEGER, updated TEXT, data TEXT)"
            )
            if op == "draft/list":
                return {
                    "items": [
                        dict(row)
                        for row in db.execute(
                            "SELECT id,kind,name,seq,updated FROM work_drafts WHERE data IS NOT NULL ORDER BY updated DESC"
                        )
                    ]
                }
            if not isinstance(key, str) or not key or len(key) > 80:
                raise ValueError("Invalid draft id")
            if op == "draft/save":
                if (
                    data["kind"] not in ("study", "trade")
                    or type(data["seq"]) is not int
                    or not 0 < data["seq"] < 2**53
                    or not isinstance(data["name"], str)
                    or data["data"] is not None
                    and not isinstance(data["data"], dict)
                ):
                    raise ValueError("Invalid draft")
                payload = (
                    None if data["data"] is None else json.dumps(data["data"], allow_nan=False)
                )
                db.execute(
                    """INSERT INTO work_drafts VALUES (?,?,?,?,CURRENT_TIMESTAMP,?)
                    ON CONFLICT(id) DO UPDATE SET name=excluded.name,seq=excluded.seq,updated=excluded.updated,data=excluded.data
                    WHERE excluded.seq>work_drafts.seq AND excluded.kind=work_drafts.kind AND work_drafts.data IS NOT NULL""",
                    (key, data["kind"], data["name"], data["seq"], payload),
                )
                return {"saved": bool(db.execute("SELECT changes()").fetchone()[0])}
            if op == "draft/open":
                item = db.execute(
                    "SELECT * FROM work_drafts WHERE id=? AND data IS NOT NULL", (key,)
                ).fetchone()
                if item:
                    return {**dict(item), "data": json.loads(item["data"])}
            raise ValueError("Unknown work draft")
    if op.startswith("trade/"):
        from .trade_api import handle_trade

        return handle_trade(lib, op[6:], data)
    if op == "models":
        return {"items": lib.models.catalog()}
    if op == "validate":
        from .decisions import check_measurements

        definition = Study.model_validate(data["study"])
        check_measurements(definition)
        return definition.model_dump()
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
    if op == "estimate":
        selected = Study.model_validate(data["study"])
        lib.models.check(selected.models)
        return estimate_study(selected, data.get("detail", "full"))
    if op in {"cancel", "progress"}:
        with _lock:
            job = _jobs.get(key)
            if job and op == "progress":
                return dict(**job.status, elapsed_s=monotonic() - job.start)
            if job:
                job.event.set()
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
            with active_job(data) as task:
                result = run_study(
                    study,
                    task.event.is_set,
                    detail=data.get("detail", "full"),
                    progress=task.progress,
                    models=lib.models,
                )
                task.progress(dict(phase="Saving", completed=0, total=1))
                key = uuid.uuid4().hex
                response = summary(result, key)
                if data.get("baseline"):
                    from .insights import validate_review

                    response["review"] = validate_review(
                        result, {"baseline": data["baseline"], "experiment": data.get("experiment")}
                    )
                raw = zlib.compress(result.model_dump_json().encode())
                task.check()
                db.execute(
                    "INSERT INTO studies VALUES (?,?,?,?)", (key, study.name, result.created, raw)
                )
                if response.get("review"):
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS design_reviews(id TEXT PRIMARY KEY, data TEXT)"
                    )
                    db.execute(
                        "INSERT INTO design_reviews VALUES (?,?)",
                        (key, json.dumps(response["review"])),
                    )
                return response
        row = db.execute("SELECT data FROM studies WHERE id=?", (key,)).fetchone()
        if row is None:
            raise ValueError("Unknown study snapshot")
    result = StudyResult.model_validate_json(zlib.decompress(row[0]))
    if op == "review":
        return review_for(lib.db, key, result, data["review"])
    if op == "snapshot":
        return "application/json", result.model_dump_json().encode()
    from .verification import VerificationReport, verify_study

    verified = None
    if op == "verify":
        with active_job(data) as task:
            verified = verify_study(
                result,
                minimum_event_s=data.get("minimum_event_s"),
                models=lib.models,
                cancel=task.event.is_set,
                progress=task.progress,
            )
            task.check()
    if op == "attach":
        verified = VerificationReport.model_validate(data["report"])
        if not verified.applies_to(result):
            raise ValueError("Verification report belongs to a different snapshot")
    with closing(sqlite3.connect(lib.db)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS engineering_checks(id TEXT PRIMARY KEY, evidence BLOB, origin TEXT)"
        )
        if verified:
            db.execute(
                "INSERT OR REPLACE INTO engineering_checks VALUES (?,?,?)",
                (
                    key,
                    zlib.compress(verified.model_dump_json().encode()),
                    "imported" if op == "attach" else "local",
                ),
            )
        entry = db.execute(
            "SELECT evidence,origin FROM engineering_checks WHERE id=?", (key,)
        ).fetchone()
    if entry:
        verified = VerificationReport.model_validate_json(zlib.decompress(entry[0]))
        if not verified.applies_to(result):
            raise ValueError("Saved verification is stale")
        for c in result.cases:
            c._checks_data["report"] = verified.model_dump()
            c._checks_data["verification_rows"] = [
                {
                    **{
                        k: v
                        for k, v in record.items()
                        if k not in ("pair_counts", "checks", "completed")
                    },
                    "requirement": check.get("name"),
                    "margin": check.get("margin"),
                    "unit": check.get("unit"),
                    "verdict": check.get("status"),
                }
                for record in verified.convergence
                if record["design"] == c.name
                for check in (record["checks"] or [{}])
            ]
            c._checks_data["residual_rows"] = [
                dict(quantity=r["quantity"], elapsed_s=t, residual=value, tolerance=r["tolerance"])
                for r in verified.references
                if r["quantity"].startswith(c.name + " / ")
                for t, value in r["residuals"]
            ]
    review = review_for(lib.db, key, result)
    if op in ("diagnose", "experiment"):
        from .exploration import explore

        return explore(
            result, data, op == "experiment", bool(verified and verified.status != "verified")
        )
    if op == "impact":
        by_name = {c.name: c for c in result.cases}
        return {"rows": impact(result, by_name[data["baseline"]], by_name[data["candidate"]])}
    if op in ("open", "verify", "attach"):
        response = summary(result, key)
        response["review"] = review
        if verified:
            response.update(verification=verified.model_dump(), origin=entry[1])
            if verified.status != "verified":
                response.update(
                    conclusion="Recommendation withheld. Inspect Engineering Verification.",
                    ranking=[],
                )
        return response
    if op == "plots":
        panels = data["panels"]
        if not isinstance(panels, list) or len(panels) > 32:
            raise ValueError("Choose at most 32 panels")
        return {"plots": plot_data(result, panels)}
    index = int(data.get("case", 0))
    if not 0 <= index < len(result.cases):
        raise ValueError("Unknown design")
    case = result.cases[index]
    if op == "replay":
        return replay_variant(case, int(data["variant"])).model_dump()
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
        return FORMATS[fmt], export_study(result, fmt, q, index, data.get("y", ""), review=review)
    raise ValueError("Unknown study operation")
