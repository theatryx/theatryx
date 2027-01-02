"""Offline equipment definitions. A shared folder contains data only, never a database."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
import zlib
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol, Self

from pydantic import Field, model_validator

from ..contracts import Contract
from ..mission import Name
from .models import Facility, Instrument, PlatformProfile, Satellite, Scenario, Sensor, SourceObject
from .providers import Row

if TYPE_CHECKING:
    from .server import Library

LIMIT = 4 * 1024**2
FILE = re.compile(r"equipment-([a-f0-9]{32})-([1-9][0-9]{0,8})\.json")
ORIGIN = "Equipment"


class Payload(Contract):
    kind: Literal["platform", "assembly", "sensor", "capability"]
    group: Literal["satellites", "facilities", "sensors"]
    root: Name
    platform: Satellite | Facility | None = None
    profile: PlatformProfile | None = None
    sensors: dict[Name, Sensor] = Field(default_factory=dict, max_length=1000)
    instruments: dict[Name, Instrument] = Field(default_factory=dict, max_length=1000)
    model_version: Literal["1", "2", "3", "4"]

    @model_validator(mode="after")
    def valid(self) -> Self:
        if self.kind == "capability":
            if (
                self.sensors
                or self.platform
                or not (
                    (
                        self.group == "sensors"
                        and set(self.instruments) == {self.root}
                        and not self.profile
                    )
                    or (self.group != "sensors" and self.profile and not self.instruments)
                )
            ):
                raise ValueError("Choose an object with configured capabilities.")
            return self
        if self.kind == "sensor":
            if (
                self.group != "sensors"
                or self.platform
                or self.profile
                or set(self.sensors) != {self.root}
            ):
                raise ValueError("Select one sensor.")
        else:
            if not (
                (self.group == "satellites" and isinstance(self.platform, Satellite))
                or (self.group == "facilities" and isinstance(self.platform, Facility))
            ):
                raise ValueError("Choose a spacecraft or site.")
            if (self.kind == "platform" and self.sensors) or any(
                s.platform != self.root for s in self.sensors.values()
            ):
                raise ValueError("Assembly sensors must be attached to the platform.")
        if not self.instruments.keys() <= self.sensors.keys():
            raise ValueError("Missing sensor for a capability.")
        return self


class Component(Contract):
    version: Literal["1"] = "1"
    id: str = Field(pattern="^[0-9a-f]{32}$")
    revision: int = Field(ge=1, le=999999999, strict=True)
    name: str = Field(min_length=1, max_length=150, pattern=r"\S")
    source: str = Field(min_length=1, max_length=300, pattern=r"\S")
    description: str = Field(default="", max_length=2000)
    applicability: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    change: str = Field(default="", max_length=500)
    updated: datetime
    payload: Payload

    def checksum(self) -> str:
        return sha256(self.model_dump_json().encode()).hexdigest()

    def info(self) -> Row:
        value = self.model_dump(mode="json", exclude={"payload"})
        return dict(
            value,
            category=self.payload.profile.kind
            if self.payload.profile and self.payload.profile.kind
            else {"satellites": "spacecraft", "facilities": "fixed", "sensors": "sensor"}[
                self.payload.group
            ],
            kind=self.payload.kind,
            group=self.payload.group,
            capabilities=sorted(
                {
                    field
                    for profile in (self.payload.profile, *self.payload.instruments.values())
                    if profile is not None
                    for field, value in profile.model_dump(
                        exclude_none=True, exclude_defaults=True
                    ).items()
                    if value is not None
                }
            ),
            model_version=self.payload.model_version,
            sha256=self.checksum(),
        )


class EquipmentProvider(Protocol):
    def entries(self) -> list[Component]: ...
    def read(self, key: str, revision: int) -> Component: ...
    def publish(self, item: Component) -> None: ...


def _path(root: Path, key: str, revision: int) -> Path:
    if not isinstance(key, str) or type(revision) is not int:
        raise ValueError("Invalid equipment reference.")
    name = f"equipment-{key}-{revision}.json"
    if not FILE.fullmatch(name):
        raise ValueError("Invalid equipment reference.")
    return root / name


class Folder:
    """Publish an immutable revision by a single no-overwrite filesystem operation."""

    def __init__(self, root: Path):
        self.root = root

    def entries(self) -> list[Component]:
        result = []
        for p in self.root.iterdir():
            if match := FILE.fullmatch(p.name):
                result.append(self.read(match[1], int(match[2])))
        return result

    def read(self, key: str, revision: int) -> Component:
        p = _path(self.root, key, revision)
        if not p.exists():
            raise FileNotFoundError("Equipment revision is unavailable")
        if p.is_symlink() or not p.is_file() or p.stat().st_size > LIMIT:
            raise ValueError("Equipment revision missing, unsafe or too large.")
        with p.open("rb") as f:
            raw = f.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError("Equipment exceeds 4 MiB.")
        envelope = json.loads(raw)
        item = Component.model_validate_json(json.dumps(envelope["component"]))
        if item.id != key or item.revision != revision or item.checksum() != envelope["sha256"]:
            raise ValueError("Changed equipment file. Inspect the source revision.")
        return item

    def publish(self, item: Component) -> None:
        final = _path(self.root, item.id, item.revision)
        tmp = self.root / ("." + uuid.uuid4().hex + ".tmp")
        data = json.dumps(
            dict(component=item.model_dump(mode="json"), sha256=item.checksum()), ensure_ascii=False
        ).encode()
        if len(data) > LIMIT:
            raise ValueError("Equipment exceeds 4 MiB.")
        try:
            with tmp.open("xb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            # Windows rename cannot replace an existing target. POSIX link is also exclusive.
            if os.name == "nt":
                os.rename(tmp, final)
            else:
                os.link(tmp, final)
        except FileExistsError as ex:
            raise ValueError(
                "Another editor published this revision. Refresh and review their changes."
            ) from ex
        finally:
            tmp.unlink(missing_ok=True)


def extract(doc: Scenario, key: str, kind: str) -> Payload:
    s = doc.model_dump()
    group = next((k for k in ("satellites", "facilities", "sensors") if key in s[k]), None)
    if not group:
        raise ValueError("Select a platform or sensor.")
    platform = s[group][key].copy() if group != "sensors" and kind != "capability" else None
    if platform:
        # A single orbit can be reused without its source constellation membership.
        platform.pop("constellation", None)
    sensors = {
        i: v
        for i, v in s["sensors"].items()
        if (kind == "sensor" and i == key) or (kind == "assembly" and v["platform"] == key)
    }
    engineering = s.get("engineering", {})
    instruments = engineering.get("sensors", {})
    return Payload.model_validate(
        dict(
            kind=kind,
            group=group,
            root=key,
            platform=platform,
            profile=engineering.get("platforms", {}).get(key),
            sensors=sensors,
            model_version=doc.model_version,
            instruments={
                i: v
                for i, v in instruments.items()
                if i in sensors or (kind == "capability" and i == key)
            },
        )
    )


def install(doc: Scenario, item: Component, origin: str, args: Row) -> Row:
    """Prepare a complete candidate. Studio commits only the reviewed, validated copy."""
    d = doc.model_dump()
    payload = item.payload
    group = payload.group
    updating = args.get("replace")
    sources = d["sources"]
    used = (
        set(sources)
        | set(doc.satellites)
        | set(doc.facilities)
        | set(doc.sensors)
        | set(doc.analyses)
    )

    def new_id(prefix: str) -> str:
        i = 1
        while prefix + str(i) in used:
            i += 1
        value = prefix + str(i)
        used.add(value)
        return value

    if updating:
        old = sources.get(updating, {})
        record = old.get("fields", {})
        if (
            old.get("kind") != ORIGIN
            or record.get("component") != item.id
            or record.get("library") != origin
            or record.get("slot") != "root"
            or updating not in d[group]
            or item.revision <= int(record["revision"])
        ):
            raise ValueError(
                "Select the original object and a newer revision from the same library."
            )
        root = updating
    elif payload.kind == "capability":
        root = args.get("parent")
        if root not in d[group]:
            raise ValueError("Select a compatible destination object.")
        if root in sources:
            raise ValueError("Choose a destination without an imported source record.")
    else:
        root = new_id("sensor" if group == "sensors" else "platform")

    def stamp(key: str, slot: str) -> None:
        sources[key] = SourceObject(
            name=item.name,
            kind=ORIGIN,
            file=f"{item.name} · revision {item.revision}",
            sha256=item.checksum(),
            parent=root if slot != "root" else None,
            fields=dict(
                component=item.id,
                revision=str(item.revision),
                library=origin,
                slot=slot,
                source=item.source,
                applicability=item.applicability,
                kind=payload.kind,
            ),
        ).model_dump()

    if payload.platform:
        d[group][root] = payload.platform.model_dump()
    if payload.profile or payload.instruments:
        if not doc.engineering:
            raise ValueError(
                "Enable engineering in the destination first to use these capabilities."
            )
    if updating and payload.platform and not payload.profile and doc.engineering:
        d["engineering"]["platforms"].pop(root, None)
    if payload.profile:
        d["engineering"]["platforms"][root] = payload.profile.model_dump()
    if payload.kind == "capability" and group == "sensors":
        d["engineering"]["sensors"][root] = payload.instruments[payload.root].model_dump()
    stamp(root, "root")
    if d["scenario_version"] == "1":
        d["scenario_version"] = "2"
    members = {
        v["fields"].get("slot"): k
        for k, v in sources.items()
        if v.get("parent") == root and v["kind"] == ORIGIN
    }
    if updating and not members.keys() <= payload.sensors.keys():
        raise ValueError(
            "The assembly removes or renames sensors. Insert a separate copy to preserve existing references."
        )
    inserted = []
    for slot, sensor in payload.sensors.items():
        single = payload.kind == "sensor"
        key = root if single else (members.get(slot) or new_id("sensor"))
        parent = (
            (d["sensors"][root]["platform"] if updating else args.get("parent")) if single else root
        )
        if parent not in d["facilities"] and parent not in d["satellites"]:
            raise ValueError("Choose a destination platform for the sensor.")
        value = sensor.model_dump()
        value["platform"] = parent
        if sensor.target:
            mapped = args.get("targets", {}).get(slot)
            if not mapped:
                raise ValueError("Map the tracking target before adding the sensor.")
            value["target"] = mapped
        d["sensors"][key] = value
        if slot in payload.instruments:
            d["engineering"]["sensors"][key] = payload.instruments[slot].model_dump()
        elif updating and doc.engineering:
            d["engineering"]["sensors"].pop(key, None)
        if not single:
            stamp(key, slot)
        inserted.append(key)
    if args.get("activate"):
        if not inserted:
            raise ValueError("This item has no attached sensors to select.")
        if args.get("analysis") not in d["analyses"]:
            raise ValueError("Select an analysis first.")
        ids = d["analyses"][args["analysis"]]["sensors"]
        ids.extend(k for k in inserted if k not in ids)
    return dict(object=root, scenario=Scenario.model_validate(d).model_dump(), sensors=inserted)


class Equipment:
    def __init__(self, lib: Library):
        self.db = lib.db
        base = lib.db.parent
        local = base / "equipment"
        local.mkdir(exist_ok=True)
        self.local: EquipmentProvider = Folder(local)
        self.team: EquipmentProvider | None = None
        self.cache: EquipmentProvider | None = None
        if lib.team_library is not None:
            self.team = Folder(lib.team_library)
            cache = base / "equipment-cache" / sha256(str(lib.team_library).encode()).hexdigest()
            cache.mkdir(parents=True, exist_ok=True)
            self.cache = Folder(cache)

    def remember(self, item: Component) -> None:
        if self.cache:
            try:
                cached = self.cache.read(item.id, item.revision)
            except FileNotFoundError:
                try:
                    self.cache.publish(item)
                    return
                except ValueError:
                    cached = self.cache.read(item.id, item.revision)
            if cached.checksum() != item.checksum():
                raise ValueError("The shared revision differs from its cached copy.")

    def handle(self, op: str, args: Row) -> Row:
        if op == "validate":
            candidate = Scenario.model_validate(args["scenario"])
            return extract(candidate, args["object"], args["kind"]).model_dump(mode="json")
        if op == "archive":
            if args.get("target") != "local" or type(args.get("archived")) is not bool:
                raise ValueError("Archive personal equipment only.")
            entry = self.local.read(args["id"], args["revision"])
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS archived_equipment(id TEXT PRIMARY KEY)")
                db.execute(
                    "INSERT OR IGNORE INTO archived_equipment VALUES(?)"
                    if args["archived"]
                    else "DELETE FROM archived_equipment WHERE id=?",
                    (entry.id,),
                )
            return {"archived": args["archived"]}
        if op == "usage":
            _path(Path("."), args["id"], args["revision"])
            used = []
            with closing(sqlite3.connect(self.db)) as db:
                tables = {
                    r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
                }
                for table in ("studies", "trades", "scenarios"):
                    if table not in tables:
                        continue
                    for name, raw in db.execute(f"SELECT name,data FROM {table}"):
                        if table == "scenarios":
                            designs = [json.loads(raw)]
                        else:
                            spec = json.loads(zlib.decompress(raw))["study"]
                            designs = spec.get("base", spec)["designs"].values()
                        versions = sorted(
                            {
                                source["fields"]["revision"]
                                for doc in designs
                                for source in doc.get("sources", {}).values()
                                if source.get("kind") == ORIGIN
                                and source.get("fields", {}).get("component") == args["id"]
                                and source["fields"].get("library") == args["target"]
                                and "revision" in source["fields"]
                            }
                        )
                        if versions:
                            used.append(dict(name=name, kind=table, revisions=versions))
            return {"usage": used}
        if op == "list":
            with closing(sqlite3.connect(self.db)) as db:
                db.execute("CREATE TABLE IF NOT EXISTS archived_equipment(id TEXT PRIMARY KEY)")
                hidden = {r[0] for r in db.execute("SELECT id FROM archived_equipment")}
            items = [
                dict(v.info(), target="local", archived=v.id in hidden)
                for v in self.local.entries()
            ]
            offline = False
            warnings = []
            if self.team and self.cache:
                try:
                    shared = self.team.entries()
                    for item in shared:
                        self.remember(item)
                except (OSError, ValueError, KeyError, TypeError) as ex:
                    offline = True
                    warnings.append(
                        "Shared library unavailable or invalid. Using cached copies. "
                        + str(ex)[:240]
                    )
                    shared = self.cache.entries()
                items.extend(dict(v.info(), target="team", cached=offline) for v in shared)
            return dict(
                items=sorted(items, key=lambda x: (x["name"], -x["revision"])),
                offline=offline,
                team=bool(self.team),
                warnings=warnings,
            )
        target = args.get("target")
        store = self.team if target == "team" else self.local if target == "local" else None
        if store is None:
            raise ValueError("Choose a configured equipment library.")
        if op == "publish":
            key = args.get("id") or uuid.uuid4().hex
            rev = args.get("revision", 0)
            _path(Path("."), key, rev or 1)
            if bool(rev) != bool(args.get("id")):
                raise ValueError("Specify the current revision when updating.")
            if "component" in args:
                original = Component.model_validate_json(json.dumps(args["component"]))
                payload = original.payload
            else:
                doc = Scenario.model_validate(args["scenario"])
                payload = extract(doc, args["object"], args["kind"])
            if rev:
                previous = store.read(key, rev)
                if (previous.payload.kind, previous.payload.group) != (payload.kind, payload.group):
                    raise ValueError("The kind of equipment cannot change between revisions.")
                if not args.get("change", "").strip():
                    raise ValueError("Describe the changes in this revision.")
            entry = Component(
                id=key,
                revision=rev + 1,
                updated=datetime.now(UTC),
                name=args["name"],
                source=args["source"],
                description=args.get("description", ""),
                applicability=args["applicability"],
                change=args.get("change", ""),
                payload=payload,
            )
            store.publish(entry)
            if target == "team":
                self.remember(entry)
            return entry.info()
        if op not in ("get", "apply"):
            raise ValueError("Unknown equipment operation.")
        key, rev = args["id"], args["revision"]
        _path(Path("."), key, rev)
        if target == "team" and self.cache:
            try:
                item = self.cache.read(key, rev)
            except FileNotFoundError:
                item = store.read(key, rev)
                self.remember(item)
        else:
            item = store.read(key, rev)
        if op == "get":
            return item.model_dump(mode="json")
        return install(Scenario.model_validate(args["scenario"]), item, str(target), args)


def handle_equipment(lib: Library, op: str, args: Row) -> Row:
    try:
        return Equipment(lib).handle(op, args)
    except OSError as ex:
        raise ValueError(
            "Cannot access the equipment folder. Check permissions and connectivity, then retry explicitly."
        ) from ex
