"""Read supplied STK data in memory. Archive members never become filesystem paths."""

import gzip
import io
import re
import stat
import zipfile
import zlib
from collections.abc import Mapping, Sequence
from pathlib import Path, PurePosixPath

from ..errors import MissionError

MAX_INPUT = 64 << 20
MAX_CONTENT = 256 << 20
MAX_MEMBERS = 4096
OBJECT_TYPES = {
    ".sc": "Scenario",
    ".f": "Facility",
    ".t": "Target",
    ".plc": "Place",
    ".sa": "Satellite",
    ".sn": "Sensor",
    ".e": "Ephemeris",
}
ARCHIVES = {".vdf", ".zip"}


def invalid(message: str) -> MissionError:
    return MissionError("stk_import", message)


def clean_name(name: str) -> str:
    name = name.replace("\\", "/")
    if (
        len(name) > 1024
        or ":" in name
        or any(ord(c) < 32 for c in name)
        or any(part in {"", ".", ".."} for part in name.split("/"))
    ):
        raise invalid("Supply unique relative file names inside the study")
    return name


def vdf_members(raw: bytes) -> dict[str, bytes]:
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        header = bytearray()
        while len(header) < 2**20:
            line = stream.readline(8192)
            if not line or len(line) >= 8192:
                raise invalid("Unrecognized or protected VDF header")
            header.extend(line)
            if line.strip() == b"End Header":
                break
        else:
            raise invalid("VDF manifest exceeds 1 MiB")
        lines = bytes(header).decode("utf-8-sig", "strict").splitlines()
        if not re.fullmatch(r"agi\.v_(11|12|13)\.\d+", lines[0]):
            raise invalid("Unrecognized or protected VDF format")
        if (
            not re.fullmatch(r"WrittenBy STK (11|12|13)\.[\d.]+", lines[1])
            or lines[2] != "Begin Header"
        ):
            raise invalid("Unrecognized VDF author or header")
        section = ""
        names: list[str] = []
        for line_text in lines[3:-1]:
            entry = line_text.strip()
            if not section:
                if entry not in {"Begin MetaData", "Begin ExternalFiles", "Begin VDFFiles"}:
                    raise invalid("Unsupported VDF header settings")
                section = entry.split()[1]
            elif entry == "End " + section:
                section = ""
            elif section == "VDFFiles" and entry.startswith("Name "):
                names.append(clean_name(entry[5:]))
            elif section == "VDFFiles" and entry not in {"Begin File", "End File"}:
                raise invalid("Unsupported VDF member settings")
        if section or not 0 < len(names) <= MAX_MEMBERS:
            raise invalid("Invalid VDF manifest")
        output = {}
        seen: set[str] = set()
        total = 0
        for name in names:
            if name.casefold() in seen and PurePosixPath(name).suffix.lower() in OBJECT_TYPES:
                raise invalid("Duplicate VDF member name")
            seen.add(name.casefold())
            field = stream.readline(32).strip()
            if not re.fullmatch(rb"\d{1,10}", field):
                raise invalid("Invalid VDF member length")
            size = int(field)
            total += size
            if total > MAX_CONTENT:
                raise invalid("Expanded VDF exceeds 256 MiB")
            data = stream.read(size)
            if len(data) != size:
                raise invalid("Truncated VDF member")
            if PurePosixPath(name).suffix.lower() in OBJECT_TYPES:
                output[name] = data
        if stream.read(1):
            raise invalid("Unexpected data after the VDF manifest")
        return output


def zip_members(raw: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_MEMBERS or sum(e.file_size for e in entries) > MAX_CONTENT:
            raise invalid("ZIP exceeds the expanded study limit")
        output = {}
        seen: set[str] = set()
        for entry in entries:
            name = clean_name(entry.filename.rstrip("/"))
            if entry.flag_bits & 1 or stat.S_ISLNK(entry.external_attr >> 16):
                raise invalid("Encrypted entries and symbolic links are unsupported")
            if name.casefold() in seen:
                raise invalid("Duplicate ZIP member name")
            seen.add(name.casefold())
            if not entry.is_dir() and PurePosixPath(name).suffix.lower() in OBJECT_TYPES:
                output[name] = archive.read(entry)
        return output


def unpack(sources: Mapping[str, bytes]) -> dict[str, bytes]:
    if len(sources) > MAX_MEMBERS or sum(map(len, sources.values())) > MAX_INPUT:
        raise invalid("Supply at most 4096 files and 64 MiB per import")
    result: dict[str, bytes] = {}
    seen: set[str] = set()
    for name, raw in sources.items():
        name = clean_name(name)
        ext = PurePosixPath(name).suffix.lower()
        if ext in ARCHIVES:
            if len(sources) != 1:
                raise invalid("Select one archive, or a set of loose files")
            try:
                result = vdf_members(raw) if ext == ".vdf" else zip_members(raw)
            except (
                OSError,
                EOFError,
                UnicodeError,
                IndexError,
                zipfile.BadZipFile,
                zlib.error,
                NotImplementedError,
            ) as exc:
                raise invalid("Unreadable, damaged or protected STK archive") from exc
        elif ext in OBJECT_TYPES:
            if name.casefold() in seen:
                raise invalid("Duplicate input name")
            seen.add(name.casefold())
            result[name] = raw
    if not result:
        raise invalid("No recognized STK scenario or object files were supplied")
    return result


def read_paths(paths: Sequence[Path]) -> dict[str, bytes]:
    sources: dict[str, bytes] = {}
    total = 0
    for path in paths:
        for file in path.rglob("*") if path.is_dir() else [path]:
            allowed = OBJECT_TYPES.keys() if path.is_dir() else OBJECT_TYPES.keys() | ARCHIVES
            if file.suffix.lower() not in allowed:
                continue
            if file.is_symlink() or (
                path.is_dir() and not file.resolve().is_relative_to(path.resolve())
            ):
                raise invalid("Supply regular files inside the selected directory")
            if not file.is_file():
                continue
            name = file.relative_to(path).as_posix() if path.is_dir() else file.name
            if name in sources or len(sources) >= MAX_MEMBERS:
                raise invalid("Too many files or duplicate input name")
            with file.open("rb") as stream:
                raw = stream.read(MAX_INPUT - total + 1)
            total += len(raw)
            if total > MAX_INPUT:
                raise invalid("Selected files exceed 64 MiB")
            sources[name] = raw
    return sources
