"""Bounded, data-only evidence transfer. Never extract paths or enable models."""

from __future__ import annotations

import io
import json
import sqlite3
import uuid
import zipfile
import zlib
from contextlib import closing
from hashlib import sha256
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any

from .decisions import StudyResult
from .verification import VerificationReport, fingerprint

if TYPE_CHECKING:
    from .server import Library

LIMIT = 64 * 1024**2
EXPANDED = 256 * 1024**2
VERSION = "2"


def _files(z: zipfile.ZipFile) -> dict[str, str]:
    entries = z.infolist()
    if len(entries) > 128 or sum(e.file_size for e in entries) > EXPANDED:
        raise ValueError("Evidence exceeds 128 entries or 256 MiB expanded.")
    result = {}
    seen: set[str] = set()
    for e in entries:
        name = e.filename
        if (
            name.casefold() in seen
            or "\\" in name
            or ":" in name
            or name.startswith("/")
            or ".." in PurePosixPath(name).parts
            or name != str(PurePosixPath(name))
            or e.flag_bits & 1
            or e.compress_type not in (0, 8)
            or e.file_size > LIMIT
        ):
            raise ValueError("Unsafe, duplicate or oversized ZIP entry (64 MiB per file).")
        seen.add(name.casefold())
        if name != "manifest.json":
            result[name] = sha256(z.read(e)).hexdigest()
    return result


def manifest(z: zipfile.ZipFile, identity: str, status: str) -> None:
    record = dict(
        export_version=VERSION, fingerprint=identity, verification_status=status, sha256=_files(z)
    )
    z.writestr("manifest.json", json.dumps(record, indent=2))


def _unpack(raw: bytes) -> tuple[bytes, bytes | None, dict[str, Any] | None]:
    if not 0 < len(raw) <= LIMIT:
        raise ValueError("Choose a non-empty JSON or evidence ZIP up to 64 MiB.")
    if not raw.startswith(b"PK"):
        return raw, None, None
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            files = _files(z)
            names = set(files) & {"trade.json", "study.json"}
            if len(names) != 1:
                raise ValueError("Expected exactly one study.json or trade.json.")
            metadata = None
            if "manifest.json" in z.namelist():
                record = json.loads(z.read("manifest.json"))
                if (
                    not isinstance(record, dict)
                    or record.get("export_version") != VERSION
                    or record.get("sha256") != files
                    or not record.get("fingerprint")
                ):
                    raise ValueError("Invalid evidence manifest or changed file.")
                metadata = record
            report = z.read("verification.json") if "verification.json" in files else None
            if "decision.json" in files:
                if not metadata:
                    raise ValueError("Decision evidence needs a manifest.")
                record = json.loads(z.read("decision.json"))
                if (
                    not isinstance(record, dict)
                    or record.get("version") != "1"
                    or record.get("fingerprint") != metadata["fingerprint"]
                    or not isinstance(record.get("review"), dict)
                ):
                    raise ValueError("Invalid decision evidence.")
                metadata["review"] = record["review"]
            return z.read(names.pop()), report, metadata
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError) as exc:
        raise ValueError("Unreadable evidence ZIP.") from exc


def restore(lib: Library, raw: bytes) -> dict[str, Any]:
    from .study_api import handle, summary
    from .trade_api import handle_trade
    from .trades import TradeResult

    data, report, metadata = _unpack(raw)
    expected = metadata["fingerprint"] if metadata else None
    from .insights import review_for, validate_review

    note = metadata.get("review") if metadata else None
    obj = json.loads(data)
    if not isinstance(obj, dict):
        raise ValueError("Choose a study or trade snapshot.")
    if "trials" in obj:
        trade = TradeResult.model_validate_json(data)
        if expected and expected != trade.fingerprint:
            raise ValueError("Wrong trade identity.")
        if metadata and metadata.get("verification_status") != trade.verification["status"]:
            raise ValueError("Verification status mismatch.")
        if report and json.loads(report) != trade.verification:
            raise ValueError("Verification does not match this trade.")
        if note:
            validate_review(trade, note)
        response = handle_trade(lib, "import", {"snapshot": data})
        assert isinstance(response, dict)
        if note:
            response["review"] = review_for(lib.db, response["id"], trade, note)
        return dict(response, kind="trade")
    study = StudyResult.model_validate_json(data)
    if expected and expected != fingerprint(study):
        raise ValueError("Wrong study identity.")
    checked = VerificationReport.model_validate_json(report) if report is not None else None
    if metadata and metadata.get("verification_status") != (
        checked.status if checked else "provisional"
    ):
        raise ValueError("Verification status mismatch.")
    if checked and not checked.applies_to(study):
        raise ValueError("Verification belongs to a different study.")
    if note:
        validate_review(study, note)
    key = uuid.uuid4().hex
    summary(study, key)
    with closing(sqlite3.connect(lib.db)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS studies(id TEXT PRIMARY KEY,name TEXT,created TEXT,data BLOB)"
        )
        db.execute(
            "INSERT INTO studies VALUES(?,?,?,?)",
            (key, study.study.name, study.created, zlib.compress(data)),
        )
        if report:
            db.execute(
                "CREATE TABLE IF NOT EXISTS engineering_checks(id TEXT PRIMARY KEY,evidence BLOB,origin TEXT)"
            )
            db.execute(
                "INSERT INTO engineering_checks VALUES(?,?,?)",
                (key, zlib.compress(report), "imported"),
            )
    if note:
        review_for(lib.db, key, study, note)
    opened = handle(lib, "open", {"id": key})
    assert isinstance(opened, dict)
    return dict(opened, kind="study")
