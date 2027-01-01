"""On-demand public catalog lookups and offline, atomic scenario edits."""

import hashlib
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pydantic import Field

from ..contracts import Contract
from ..mission import MAX_BYTES
from .gp import GPOrbit
from .models import MAX_SCENE_SATELLITES, TLE, Scenario, SourceObject

CEOS = "https://ceos-capabilities.org/api/"
GP = "https://celestrak.org/NORAD/elements/gp.php?"
SATNOGS = "https://db.satnogs.org/api/tle/?format=json"
ATTRIBUTION = (
    "CEOS MIM Database, https://database.eohandbook.com "
    "(CC BY 4.0, https://creativecommons.org/licenses/by/4.0/). "
    "Studio saved selected instrument properties as text."
)
MAX_DOWNLOAD = 48 * 1024**2


class CatalogUnavailable(ValueError):
    """The provider could not be reached and there is no saved response."""


def satnogs_record(row: dict[str, Any]) -> dict[str, Any]:
    from sgp4.api import WGS72, Satrec
    from sgp4.exporter import export_omm

    tle = TLE(frame="TEME", line1=row["tle1"], line2=row["tle2"])
    satellite = Satrec.twoline2rv(tle.line1, tle.line2, WGS72)
    if satellite.satnum != row["norad_cat_id"]:
        raise ValueError("SatNOGS catalog ID differs from the element set")
    record: dict[str, Any] = export_omm(satellite, row["tle0"].removeprefix("0 ").strip())
    record.update(
        TLE_LINE1=tle.line1,
        TLE_LINE2=tle.line2,
        TLE_SOURCE=row.get("tle_source"),
        SATNOGS_UPDATED=row.get("updated"),
        ATTRIBUTION=(
            "TLE via SatNOGS DB, Libre Space Foundation "
            "(CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/). "
            "Studio converted TLE data to GP fields."
        ),
    )
    return record


def download(url: str) -> Any:
    with urlopen(
        Request(url, headers={"User-Agent": "Theatryx-Studio/0.0.3", "Accept": "application/json"}),
        timeout=6 if url.startswith(GP) else 20,
    ) as response:
        raw = response.read(MAX_DOWNLOAD + 1)
    if len(raw) > MAX_DOWNLOAD:
        raise ValueError("Catalog response exceeds 48 MiB")
    if url.startswith(GP) and raw.strip().lower().startswith(b"no gp data found"):
        return []
    return json.loads(raw)


class Catalog:
    def __init__(self, directory: Path):
        directory.mkdir(exist_ok=True, parents=True)
        self.db = directory / "catalog.sqlite3"

    def _get(self, url: str, ttl: int) -> tuple[Any, str, str]:
        # Separate DB from editable scenarios. Serialize cache fills across tabs and processes.
        with closing(sqlite3.connect(self.db, timeout=50)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS responses(url TEXT PRIMARY KEY, stamp REAL, data TEXT)"
            )
            db.execute("BEGIN IMMEDIATE")
            cached = db.execute("SELECT stamp,data FROM responses WHERE url=?", (url,)).fetchone()
            now = time.time()
            status = "cached"
            if cached and now - cached[0] < ttl:
                stamp, raw = cached
                value = json.loads(raw)
            else:
                try:
                    value = download(url)
                except (ValueError, OSError) as exc:
                    if not cached:
                        if isinstance(exc, OSError):
                            raise CatalogUnavailable(f"Catalog unavailable: {exc}") from exc
                        raise ValueError(f"Catalog unavailable: {exc}") from exc
                    stamp, raw = cached
                    value, status = json.loads(raw), "offline copy"
                else:
                    stamp, status = now, "downloaded"
                    db.execute(
                        "INSERT OR REPLACE INTO responses VALUES(?,?,?)",
                        (url, stamp, json.dumps(value)),
                    )
            return (
                value,
                datetime.fromtimestamp(stamp, UTC).isoformat().replace("+00:00", "Z"),
                status,
            )

    def search(self, kind: str, query: str, scenario: Scenario | None = None) -> dict[str, Any]:
        query = query.strip()
        if kind not in {"NAME", "CATNR", "GROUP"} or not 1 <= len(query) <= 120:
            raise ValueError("Select a catalog search and enter a query")
        if kind == "CATNR" and not re.fullmatch(r"[1-9][0-9]{0,8}", query):
            raise ValueError("Enter a NORAD ID of up to nine digits")
        query = query.lower() if kind == "GROUP" else query.upper()
        url = GP + urlencode({kind: query, "FORMAT": "JSON"})
        source: Literal["CelesTrak GP", "SatNOGS DB TLE"] = "CelesTrak GP"
        skipped = 0
        try:
            data, stamp, status = self._get(url, 7200)
        except CatalogUnavailable:
            if kind == "GROUP":
                raise CatalogUnavailable(
                    "CelesTrak is unavailable. Search by name or NORAD ID to use SatNOGS coverage."
                ) from None
            url = SATNOGS + ("&norad_cat_id=" + query if kind == "CATNR" else "")
            try:
                records, stamp, status = self._get(url, 7200)
            except CatalogUnavailable as exc:
                raise CatalogUnavailable(
                    "CelesTrak and SatNOGS are unavailable. Check your connection and try again later."
                ) from exc
            source = "SatNOGS DB TLE"
            data = []
            for row in records:
                if kind == "NAME" and query not in row["tle0"].upper():
                    continue
                if kind == "CATNR" and str(row["norad_cat_id"]) != query:
                    continue
                try:
                    data.append(satnogs_record(row))
                except (KeyError, ValueError):
                    skipped += 1
            status = "CelesTrak unavailable · SatNOGS DB · " + status
            if skipped:
                status += f" · {skipped} invalid element sets skipped"
        if not isinstance(data, list):
            raise ValueError("Expected a list of GP records")
        matches = existing_ids(scenario) if scenario else {}
        rows = []
        for record in data:
            orbit = GPOrbit(source=source, record=record, query=url, retrieved=stamp)
            rows.append(
                {
                    "orbit": orbit.model_dump(),
                    "matches": matches.get(orbit.elements.NORAD_CAT_ID, []),
                }
            )
        return {
            "rows": rows,
            "status": status,
            "retrieved": stamp,
            "group": query if kind == "GROUP" else None,
        }

    def missions(self, query: str) -> list[dict[str, Any]]:
        key = re.sub(r"[^a-z0-9]", "", query.casefold())
        if not key:
            raise ValueError("Enter a mission name")
        data, _, _ = self._get(CEOS + "identifiers", 86400)
        found: dict[int, dict[str, Any]] = {}
        for row in data["identifiers"]:
            alias = re.sub(r"[^a-z0-9]", "", str(row["value"]).casefold())
            if row["entity_type"] == "mission" and key in alias:
                mid = int(row["entity_id"])
                found[mid] = {
                    "id": mid,
                    "name": row["forms"]["full_name"],
                    "exact": key == alias or found.get(mid, {}).get("exact", False),
                }
        return sorted(found.values(), key=lambda x: (not x["exact"], x["name"]))[:100]

    def instruments(self, mission: int) -> dict[str, Any]:
        if mission <= 0:
            raise ValueError("Invalid mission ID")
        meta, _, _ = self._get(CEOS + "meta", 300)
        data, stamp, status = self._get(CEOS + f"mission/{mission}/instruments", 300)
        return {
            "instruments": data["instruments"],
            "retrieved": stamp,
            "status": status,
            "edition": meta["registry_edition"],
        }

    def instrument(self, mission: int, instrument: int) -> "Instrument":
        listing = self.instruments(mission)
        if not any(int(i["instrument_id"]) == instrument for i in listing["instruments"]):
            raise ValueError("Instrument does not belong to the selected mission")
        record, stamp, _ = self._get(CEOS + f"instrument/{instrument}", 300)
        return Instrument(
            mission=mission,
            instrument=instrument,
            name=record["name_full"] or record["name_short"],
            edition=listing["edition"],
            retrieved=stamp,
            properties=record,
        )


class Instrument(Contract):
    mission: int = Field(gt=0)
    instrument: int = Field(gt=0)
    name: str
    edition: str
    retrieved: str
    properties: dict[str, Any]


class Selection(Contract):
    orbit: GPOrbit
    action: Literal["keep", "refresh"] = "keep"
    target: str | None = None
    instruments: list[Instrument] = Field(default_factory=list)


def existing_ids(scenario: Scenario) -> dict[int, list[str]]:
    found: dict[int, list[str]] = {}
    for key, sat in scenario.satellites.items():
        if isinstance(sat.orbit, GPOrbit):
            number = sat.orbit.elements.NORAD_CAT_ID
        elif isinstance(sat.orbit, TLE):
            from sgp4.alpha5 import from_alpha5

            number = from_alpha5(sat.orbit.line1[2:7])
        else:
            continue
        found.setdefault(number, []).append(key)
    return found


def apply_catalog(
    scenario: Scenario, selections: list[Selection], group: str | None = None
) -> Scenario:
    if not selections:
        raise ValueError("Select at least one satellite")
    data = scenario.model_dump()
    data["scenario_version"] = (
        "4" if data.get("model_version") == "4" else "3" if data.get("engineering") else "2"
    )
    matches = existing_ids(scenario)
    occupied = set().union(
        *(data[k] for k in ("satellites", "facilities", "sensors", "analyses", "sources"))
    )
    seen: set[int] = set()
    for selection in selections:
        orbit = selection.orbit
        number = orbit.elements.NORAD_CAT_ID
        if number in seen:
            raise ValueError("Duplicate NORAD ID in selection")
        seen.add(number)
        ids = matches.get(number, [])
        target = selection.target
        if (target is not None and target not in ids) or (len(ids) > 1 and target is None):
            raise ValueError("Choose the existing satellite to update")
        if ids:
            key = target or ids[0]
            if selection.action == "refresh":
                data["satellites"][key]["orbit"] = orbit.model_dump()
        else:
            key = f"norad_{number}"
            if key in occupied:
                raise ValueError(f"Object ID {key} is already used")
            data["satellites"][key] = {
                "name": orbit.record.get("OBJECT_NAME") or f"NORAD {number}",
                "orbit": orbit.model_dump(),
            }
            if group:
                data["satellites"][key]["constellation"] = group
            occupied.add(key)
        for instrument in selection.instruments:
            sid = f"{key}_ceos_{instrument.instrument}"
            url = CEOS + f"instrument/{instrument.instrument}"
            if sid in occupied and (
                data["sources"].get(sid, {}).get("file") != url
                or data["sources"][sid]["parent"] != key
            ):
                raise ValueError(f"Object ID {sid} is already used")
            fields = {
                k: v if isinstance(v, str) else json.dumps(v, sort_keys=True)
                for k, v in instrument.properties.items()
                if v is not None
            }
            fields.update(
                mission_id=str(instrument.mission),
                edition=instrument.edition,
                retrieved=instrument.retrieved,
            )
            raw = json.dumps(instrument.properties, sort_keys=True).encode()
            data["sources"][sid] = SourceObject(
                name=instrument.name,
                kind="Sensor",
                parent=key,
                file=url,
                sha256=hashlib.sha256(raw).hexdigest(),
                fields=fields,
                notes=[ATTRIBUTION],
            ).model_dump()
            occupied.add(sid)
    if len(data["satellites"]) > MAX_SCENE_SATELLITES:
        raise ValueError(f"Scenario exceeds {MAX_SCENE_SATELLITES} satellites")
    result = Scenario.model_validate(data)
    if len(result.model_dump_json().encode()) > MAX_BYTES:
        raise ValueError("Scenario exceeds 4 MiB")
    return result
