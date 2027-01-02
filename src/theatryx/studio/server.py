"""Loopback Studio server. The browser exchanges documents, never filesystem paths."""

import base64
import json
import mimetypes
import sqlite3
import threading
import uuid
import webbrowser
import zipfile
from contextlib import closing
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, ValidationError

from ..errors import MissionError
from ..mission import MAX_BYTES, validation_message
from . import (
    Scenario,
    _preflight,
    read_scenario,
    run_analysis,
    scenario_yaml,
    scene_paths,
    studio_registry,
)
from .extensions import ModelRegistry
from .models import Interval
from .reports import artifact, compare_runs
from .stk import ImportPreview, apply_stk, preview_stk
from .stk_files import MAX_INPUT, MAX_MEMBERS


class Workspace(BaseModel):
    """Small, local layout settings, independent of scenarios and run snapshots."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    layout: Literal["events", "compare", "map"]
    explorer: bool | None = None
    properties: bool | None = None
    events: tuple[int, int, float] | None = None
    compare: tuple[int, int, float] | None = None
    map: tuple[int, int, float] | None = None


class Library:
    def __init__(
        self, root: Path, models: ModelRegistry | None = None, *, team_library: Path | None = None
    ):
        self.team_library = team_library.absolute() if team_library is not None else None
        self.models = models or ModelRegistry()
        root.mkdir(parents=True, exist_ok=True)
        self.db = root / "scenarios.sqlite3"
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS scenarios (id TEXT PRIMARY KEY, name TEXT NOT NULL, revision INTEGER NOT NULL, data TEXT NOT NULL, updated TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, name TEXT NOT NULL, scenario_name TEXT NOT NULL, data BLOB NOT NULL, created TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS drafts (id TEXT PRIMARY KEY, seq INTEGER NOT NULL, name TEXT, data TEXT, updated TEXT NOT NULL)"
            )

    def workspace(self, layout: Workspace | None = None) -> dict[str, Any]:
        with closing(sqlite3.connect(self.db)) as db, db:
            if layout is not None:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS workspace (id INTEGER PRIMARY KEY, data TEXT NOT NULL)"
                )
                db.execute(
                    "INSERT OR REPLACE INTO workspace VALUES (1, ?)",
                    (layout.model_dump_json(exclude_none=True),),
                )
            elif not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='workspace'"
            ).fetchone():
                return {}
            row = db.execute("SELECT data FROM workspace WHERE id=1").fetchone()
            return (
                Workspace.model_validate_json(row[0]).model_dump(mode="json", exclude_none=True)
                if row
                else {}
            )

    def draft(self, key: str, seq: int, scenario: Scenario | None) -> None:
        uuid.UUID(key)
        if type(seq) is not int or seq < 1:
            raise ValueError("Invalid draft sequence")
        data = scenario.model_dump_json() if scenario else None
        if data and len(data.encode()) > MAX_BYTES:
            raise ValueError("Draft exceeds 4 MiB")
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(
                """INSERT INTO drafts VALUES (?,?,?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                ON CONFLICT(id) DO UPDATE SET seq=excluded.seq,name=excluded.name,data=excluded.data,
                updated=excluded.updated WHERE excluded.seq > drafts.seq""",
                (key, seq, scenario.name if scenario else None, data),
            )

    def drafts(self) -> list[dict[str, Any]]:
        with closing(sqlite3.connect(self.db)) as db:
            db.row_factory = sqlite3.Row
            return [
                dict(r)
                for r in db.execute(
                    "SELECT id,name,seq,updated FROM drafts WHERE data IS NOT NULL ORDER BY updated DESC"
                )
            ]

    def open_draft(self, key: str) -> Any:
        with closing(sqlite3.connect(self.db)) as db:
            row = db.execute(
                "SELECT data FROM drafts WHERE id=? AND data IS NOT NULL", (key,)
            ).fetchone()
            return json.loads(row[0]) if row else None

    def record(self, name: str | None, report: dict[str, Any], *, job: Any = None) -> str:
        import zlib

        if name is not None and (not isinstance(name, str) or not 1 <= len(name.strip()) <= 150):
            raise ValueError("Give the run a name of 1 to 150 characters")
        key = uuid.uuid4().hex
        data = zlib.compress(json.dumps(report, allow_nan=False).encode())
        if job:
            job.check()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(
                "INSERT INTO runs VALUES (?,?,?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))",
                (key, name.strip() if name else "", report["scenario"]["name"], data),
            )
            if name is None:
                db.execute(
                    "DELETE FROM runs WHERE id IN (SELECT id FROM runs WHERE name='' ORDER BY created DESC,rowid DESC LIMIT -1 OFFSET 12)"
                )
        return key

    def name_run(self, key: str, name: str) -> str:
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 150:
            raise ValueError("Give the run a name of 1 to 150 characters")
        with closing(sqlite3.connect(self.db)) as db, db:
            updated = db.execute(
                "UPDATE runs SET name=? WHERE id=? AND name=''", (name.strip(), key)
            )
            if (
                not updated.rowcount
                and not db.execute(
                    "SELECT 1 FROM runs WHERE id=? AND name=?", (key, name.strip())
                ).fetchone()
            ):
                raise ValueError("This run was already named or its temporary record expired")
        return key

    def runs(self) -> list[dict[str, Any]]:
        with closing(sqlite3.connect(self.db)) as db:
            db.row_factory = sqlite3.Row
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,name,scenario_name,created FROM runs WHERE name<>'' ORDER BY created DESC,id"
                )
            ]

    def run(self, key: str) -> dict[str, Any]:
        import zlib

        with closing(sqlite3.connect(self.db)) as db:
            row = db.execute("SELECT data FROM runs WHERE id=?", (key,)).fetchone()
            if row is None:
                raise ValueError("Unknown saved run")
            return dict(json.loads(zlib.decompress(row[0])))

    def listing(self) -> list[dict[str, Any]]:
        with closing(sqlite3.connect(self.db)) as db:
            db.row_factory = sqlite3.Row
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,name,revision,updated FROM scenarios ORDER BY updated DESC, name,id"
                )
            ]

    def open(self, key: str) -> dict[str, Any]:
        with closing(sqlite3.connect(self.db)) as db:
            row = db.execute("SELECT revision,data FROM scenarios WHERE id=?", (key,)).fetchone()
            if row is None:
                raise MissionError("missing_scenario", "This scenario is absent from the library")
            return {"id": key, "revision": row[0], "scenario": json.loads(row[1])}

    def save(self, scenario: Scenario, key: str | None, revision: int | None) -> dict[str, Any]:
        data = scenario.model_dump_json()
        if len(data.encode()) > MAX_BYTES:
            raise MissionError("scenario_size", "Scenario exceeds 4 MiB")
        with closing(sqlite3.connect(self.db)) as db, db:
            if key is None:
                key = uuid.uuid4().hex
                db.execute(
                    "INSERT INTO scenarios VALUES (?,?,1,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))",
                    (key, scenario.name, data),
                )
                return {"id": key, "revision": 1}
            matched = db.execute(
                "UPDATE scenarios SET name=?,data=?,revision=revision+1,updated=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=? AND revision=?",
                (scenario.name, data, key, revision),
            )
            if matched.rowcount != 1 or revision is None:
                raise MissionError(
                    "save_conflict",
                    "Another editor saved this scenario. Save As to keep your copy or reopen the library version.",
                )
            return {"id": key, "revision": revision + 1}


class Handler(BaseHTTPRequestHandler):
    server: ThreadingHTTPServer
    protocol_version = "HTTP/1.1"

    def __init__(self, *args: Any, library: Library, **kwargs: Any):
        self.library = library
        super().__init__(*args, **kwargs)

    def send_body(self, status: int, mime: str, data: bytes) -> None:
        self.send_response(status)
        if status >= 400:
            self.close_connection = True
            self.send_header("Connection", "close")
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' blob: 'wasm-unsafe-eval'; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'self' blob: data:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
        )
        self.send_header(
            "Cache-Control", "max-age=86400" if self.path.startswith("/cesium/") else "no-store"
        )
        try:
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError) as exc:
            self.close_connection = True
            self.log_error("Disconnected while sending response (%s)", type(exc).__name__)

    def reply(self, value: object, code: int = 200) -> None:
        self.send_body(
            code, "application/json; charset=utf-8", json.dumps(value, allow_nan=False).encode()
        )

    def local(self) -> bool:
        host = f"127.0.0.1:{self.server.server_address[1]}"
        if (
            self.headers.get("Host") != host
            or self.headers.get("Origin", f"http://{host}") != f"http://{host}"
        ):
            self.reply({"error": "Open Studio at its printed loopback URL"}, 403)
            return False
        return True

    def do_GET(self) -> None:
        if not self.local():
            return
        path = urlsplit(self.path).path
        resource = files("theatryx.studio")
        if path == "/api/library":
            self.reply(self.library.listing())
        elif path == "/api/workspace":
            try:
                self.reply(self.library.workspace())
            except (ValueError, sqlite3.Error):
                self.reply({"error": "Could not read workspace settings"}, 500)
        elif path == "/api/runs":
            self.reply(self.library.runs())
        elif path.startswith("/api/exports/"):
            try:
                key, kind = path.removeprefix("/api/exports/").split("/")
                mime, body = artifact(self.library.run(key), kind)
                self.send_body(200, mime, body)
            except ValueError as exc:
                self.reply({"error": str(exc)}, 404)
        elif path == "/api/drafts":
            self.reply(self.library.drafts())
        elif path.startswith("/api/drafts/"):
            self.reply(self.library.open_draft(path.removeprefix("/api/drafts/")))
        elif path.startswith("/api/runs/"):
            try:
                self.reply(self.library.run(path.removeprefix("/api/runs/")))
            except ValueError as exc:
                self.reply({"error": str(exc)}, 404)
        elif path == "/api/examples":
            from .studies import examples

            self.reply(examples())
        elif path == "/api/example":
            self.reply(
                read_scenario(resource.joinpath("example.scenario.yaml").read_bytes()).model_dump()
            )
        elif path.startswith("/api/document/"):
            try:
                self.reply(self.library.open(path.removeprefix("/api/document/")))
            except MissionError as exc:
                self.reply({"error": str(exc)}, 404)
        else:
            name = path.lstrip("/") or "index.html"
            if name.startswith("cesium/"):
                member = name.removeprefix("cesium/")
                try:
                    with (
                        resource.joinpath("web/cesium.zip").open("rb") as stream,
                        zipfile.ZipFile(stream) as bundle,
                    ):
                        data = bundle.read(member)
                except KeyError:
                    self.send_error(404)
                    return
            elif name in {
                "index.html",
                "app.css",
                "app.js",
                "progress.js",
                "startup.js",
                "mission.js",
                "journey.js",
                "architecture.js",
                "findings.js",
                "diagnostics.js",
                "fleet.js",
                "equipment.js",
                "trades.js",
                "extensions.js",
                "mission.css",
                "explore.js",
                "studies.js",
                "engineering.js",
                "map.js",
                "forms.js",
                "import.js",
                "catalog.js",
                "runs.js",
                "workspace.js",
                "explorer.js",
                "results.js",
            }:
                data = resource.joinpath("web", name).read_bytes()
            else:
                self.send_error(404)
                return
            mime = (
                {
                    ".js": "text/javascript",
                    ".css": "text/css",
                    ".html": "text/html",
                    ".wasm": "application/wasm",
                }.get(Path(name).suffix)
                or mimetypes.guess_type(name)[0]
                or "application/octet-stream"
            )
            self.send_body(200, mime, data)

    def do_POST(self) -> None:
        if not self.local():
            return
        restoring = urlsplit(self.path).path == "/api/mission/restore"
        if (
            self.headers.get("X-Theatryx") != "studio"
            or self.headers.get_content_type() != "application/json"
            and not (restoring and self.headers.get_content_type() == "application/zip")
        ):
            self.reply({"error": "Studio JSON request required"}, 403)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            action = urlsplit(self.path).path
            limit = (
                MAX_INPUT * 4 // 3 + 4 * 1024**2 if action == "/api/stk/preview" else MAX_BYTES * 2
            )
            if restoring:
                from .portable import LIMIT, restore

                limit = LIMIT
            if not 0 < length <= limit:
                self.reply({"error": "Request exceeds the Studio document limit"}, 413)
                return
            payload = self.rfile.read(length)
            if len(payload) != length:
                raise ValueError("Incomplete upload")
            if restoring:
                self.reply(restore(self.library, payload))
                return
            data = json.loads(payload)
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object")
            if action.startswith("/api/mission/"):
                from .study_api import handle

                response = handle(self.library, action.removeprefix("/api/mission/"), data)
                if isinstance(response, tuple):
                    self.send_body(200, *response)
                else:
                    self.reply(response)
                return
            if action.startswith("/api/catalog/"):
                from .catalog import Catalog, Selection, apply_catalog

                catalog = Catalog(self.library.db.parent)
                operation = action.removeprefix("/api/catalog/")
                if operation == "search":
                    self.reply(
                        catalog.search(
                            data["kind"], data["query"], Scenario.model_validate(data["scenario"])
                        )
                    )
                elif operation == "missions":
                    self.reply(catalog.missions(data["query"]))
                elif operation == "instruments":
                    self.reply(catalog.instruments(int(data["mission"])))
                elif operation == "instrument":
                    self.reply(
                        catalog.instrument(
                            int(data["mission"]), int(data["instrument"])
                        ).model_dump()
                    )
                elif operation == "apply":
                    self.reply(
                        apply_catalog(
                            Scenario.model_validate(data["scenario"]),
                            [Selection.model_validate(s) for s in data["selections"]],
                            data.get("group"),
                        ).model_dump()
                    )
                else:
                    self.send_error(404)
                return
            if action == "/api/workspace":
                self.library.workspace(Workspace.model_validate(data))
                self.reply({"saved": True})
                return
            if action == "/api/draft":
                self.library.draft(
                    data["id"],
                    data["seq"],
                    Scenario.model_validate(data["scenario"]) if data.get("scenario") else None,
                )
                self.reply({"saved": True})
                return
            if action == "/api/compare":
                self.reply(
                    compare_runs(
                        self.library.run(data["baseline"]), self.library.run(data["candidate"])
                    )
                )
                return
            if action == "/api/name-run":
                self.reply({"id": self.library.name_run(data["id"], data["name"])})
                return
            if action == "/api/stop":
                self.reply({"stopped": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if action == "/api/footprint":
                from .. import Mission, run
                from ..mission import Step

                mission = Mission(
                    schema_version="1",
                    id="footprint",
                    description="Instantaneous sensor footprint",
                    inputs={"view": data["view"]},
                    steps={
                        "outline": Step(
                            package="studio.footprint", version="1", inputs={"view": "inputs.view"}
                        )
                    },
                )
                self.reply(run(mission, studio_registry())["steps"]["outline"]["output"])
                return
            if action == "/api/eop":
                from .trajectories import pin_earth

                raw = base64.b64decode(data["file"], validate=True) if data.get("file") else None
                self.reply(pin_earth(Interval.model_validate(data["interval"]), raw).model_dump())
                return
            if action == "/api/trajectory":
                from .trajectories import read_cartesian_csv

                self.reply(read_cartesian_csv(data["csv"]).model_dump())
                return
            if action == "/api/stk/preview":
                incoming = data["files"]
                if not isinstance(incoming, list) or not 0 < len(incoming) <= MAX_MEMBERS:
                    raise ValueError("Select up to 4096 files")
                sources = {f["name"]: base64.b64decode(f["data"], validate=True) for f in incoming}
                if len(sources) != len(incoming):
                    raise ValueError("Duplicate upload names")
                self.reply(
                    preview_stk(sources, choose_linear=data.get("linear") is True).model_dump()
                )
                return
            if action == "/api/stk/apply":
                merged = apply_stk(
                    ImportPreview.model_validate(data["preview"]),
                    namespace=data.get("namespace", ""),
                    base=Scenario.model_validate(data["scenario"])
                    if data.get("scenario")
                    else None,
                    interval=Interval.model_validate(data["interval"])
                    if data.get("interval")
                    else None,
                )
                if len(merged.model_dump_json().encode()) > MAX_BYTES:
                    raise ValueError("Imported scenario exceeds 4 MiB")
                self.reply(merged.model_dump())
                return
            if action == "/api/route":
                from .routes import generate_route

                self.reply(generate_route(data["spec"]).model_dump())
                return
            if action == "/api/examples":
                from .studies import example

                base = example(data["id"])
                self.reply(
                    {
                        "base": base.model_dump(),
                        "variant": example(data["id"], True).model_dump(),
                        "plan": _preflight(
                            base,
                            "opportunities",
                            detail="summary"
                            if data["id"] in {"regional480", "robustness25"}
                            else "full",
                        ),
                    }
                )
                return
            if action == "/api/import":
                self.reply(read_scenario(data["text"].encode("utf-8")).model_dump())
                return
            if action == "/api/orbit-evidence":
                from .models import Satellite
                from .trajectories import orbit_evidence

                satellite = Satellite.model_validate(data["satellite"])
                self.reply(
                    orbit_evidence(satellite.orbit, Interval.model_validate(data["interval"]))
                )
                return
            scenario = Scenario.model_validate(data["scenario"])
            detail = data.get("detail", "full")
            if action in {"/api/plan", "/api/campaign", "/api/run"}:
                from . import campaign, plan
                from .study_api import active_job

                with active_job(data) as job:
                    if action == "/api/campaign":
                        batch = campaign(
                            scenario,
                            data["analysis"],
                            data["spec"],
                            data["goal"],
                            bool(data.get("preview")),
                            detail=detail,
                            cancel=job.event.is_set,
                            progress=job.progress,
                        )
                        job.check()
                        self.reply(batch)
                        return
                    report = run_analysis(
                        scenario,
                        data["analysis"],
                        detail=detail,
                        cancel=job.event.is_set,
                        progress=job.progress,
                    )
                    job.check()
                    if action == "/api/plan":
                        schedule = plan(
                            report, data["goal"], cancel=job.event.is_set, progress=job.progress
                        )
                        job.check()
                        self.reply(
                            {
                                "scenario": report["scenario"],
                                "analysis": data["analysis"],
                                "plan": schedule,
                            }
                        )
                    elif data.get("capture") is True or "run_name" in data:
                        job.progress(dict(phase="Saving", completed=0, total=1))
                        name = None if data.get("capture") else data["run_name"]
                        self.reply(
                            {"id": self.library.record(name, report, job=job), "report": report}
                        )
                    else:
                        self.reply(report)
            elif action == "/api/validate":
                self.reply({"status": "valid"})
            elif action == "/api/constellation":
                from . import WalkerDesign, add_constellation

                self.reply(
                    add_constellation(
                        scenario,
                        data["name"],
                        WalkerDesign.model_validate(data["design"]),
                        sensor_half_angle_deg=data.get("sensor_half_angle_deg"),
                    ).model_dump()
                )
            elif action == "/api/save":
                self.reply(self.library.save(scenario, data.get("id"), data.get("revision")))
            elif action == "/api/export":
                self.reply({"text": scenario_yaml(scenario)})
            elif action == "/api/preflight":
                self.reply(_preflight(scenario, data["analysis"], detail=detail))
            elif action == "/api/scene":
                self.reply(scene_paths(scenario))
            else:
                self.send_error(404)
        except MissionError as exc:
            self.reply({"error": str(exc)}, 409 if exc.code == "save_conflict" else 422)
        except ValidationError as exc:
            self.reply({"error": validation_message(exc)}, 422)
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OverflowError,
            RecursionError,
            IndexError,
        ) as exc:
            self.reply({"error": str(exc)}, 400)
        except (OSError, sqlite3.Error) as exc:
            self.reply({"error": str(exc)}, 500)


class StudioServer(ThreadingHTTPServer):
    # Map tiles, geometry and document requests arrive in bursts on a loopback connection.
    request_queue_size = 64


def create_server(
    root: Path,
    port: int = 0,
    *,
    models: ModelRegistry | None = None,
    team_library: Path | None = None,
) -> ThreadingHTTPServer:
    studio_registry()
    if not 0 <= port <= 65535:
        raise MissionError("invalid_port", "Port must be between 0 and 65535")
    return StudioServer(
        ("127.0.0.1", port),
        partial(Handler, library=Library(root, models, team_library=team_library)),
    )


def serve(
    root: Path | None,
    port: int,
    *,
    open_browser: bool,
    models: ModelRegistry | None = None,
    team_library: Path | None = None,
) -> None:
    with create_server(
        root or Path.home() / ".theatryx" / "studio", port, models=models, team_library=team_library
    ) as server:
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        print(f"Theatryx Studio  {url}\nPress Ctrl+C to stop.", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
