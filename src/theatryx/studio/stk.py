"""Standalone, data-only STK import. Preview and apply use the same validated models."""

import hashlib
import math
import posixpath
import re
from collections import defaultdict
from collections.abc import Mapping
from datetime import datetime
from pathlib import PurePosixPath
from typing import Any

from pydantic import Field, ValidationError

from ..contracts import Contract
from ..mission import Name
from ..packages import Station
from .models import (
    TLE,
    Facility,
    Interval,
    Label,
    Mount,
    Orbit,
    Rectangle,
    Satellite,
    Scenario,
    Sensor,
    SourceObject,
    StateSeries,
)
from .stk_files import OBJECT_TYPES, invalid, unpack

GROUND = {"Facility", "Target", "Place"}
SUFFIX = {kind.casefold(): ext for ext, kind in OBJECT_TYPES.items()}


class Candidate(Contract):
    source: SourceObject
    facility: Facility | None = None
    satellite: Satellite | None = None
    sensor: Sensor | None = None


class ImportPreview(Contract):
    name: Label
    interval: Interval | None
    objects: dict[Name, Candidate]
    notices: list[str] = Field(default_factory=list)


def section(text: str, key: str) -> str:
    found = re.search(
        r"(?ims)^[ \t]*BEGIN[ \t]+"
        + key
        + r"[ \t]*\r?$"
        + r"(.*?)^[ \t]*END[ \t]+"
        + key
        + r"[ \t]*\r?$",
        text,
    )
    return found[1] if found else ""


def field(text: str, key: str) -> str:
    found = re.search(r"(?im)^[ \t]*" + key + r"[ \t]+([^\r\n]+)", text)
    return found[1].strip().strip('"') if found else ""


def utc(value: str) -> str:
    value = re.sub(r"(\.\d{6})0+$", r"\1", value)
    for fmt in ("%d %b %Y %H:%M:%S.%f", "%d %b %Y %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt).isoformat() + "Z"
        except ValueError:
            pass
    raise ValueError("Supply an explicit UTC interval with microsecond precision or coarser")


def ground_model(name: str, props: dict[str, str], constraints: str) -> Facility:
    if (props.get("CentralBody"), props.get("DisplayAltRef"), props.get("UseTerrainInfo")) != (
        "Earth",
        "Ellipsoid",
        "Off",
    ):
        raise ValueError("Confirm Earth geodetic coordinates and ellipsoidal height")
    masks = re.findall(
        r"(?im)^[ \t]*ElevationAngle[ \t]+Min[ \t]+(\S+)[ \t]+IncludeIntervals[ \t]*\r?$",
        constraints,
    )
    if len(masks) > 1:
        raise ValueError("Resolve multiple elevation constraints")
    for line in constraints.splitlines():
        words = line.strip().split()
        if words and not (
            words == ["LineOfSight", "IncludeIntervals"]
            or words[0] in {"UsePreferredMaxStep", "PreferredMaxStep"}
            or (words[0] == "ElevationAngle" and masks and len(words) == 4 and words[1] == "Min")
        ):
            raise ValueError("Review the unsupported access constraint " + words[0][:80])
    return Facility(
        name=name,
        location=Station(
            frame="EPSG:4979",
            latitude_deg=float(props["EcfLatitude"]),
            longitude_deg=float(props["EcfLongitude"]),
            ellipsoid_height_m=float(props["EcfAltitude"]),
        ),
        minimum_elevation_deg=float(masks[0]) if masks else 0,
    )


def orbit_model(name: str, props: dict[str, str]) -> Satellite:
    if (
        props.get("Propagator"),
        props.get("CentralBody"),
        props.get("OrbElemCoordSys"),
        props.get("PropagationCoordSys"),
    ) != ("TwoBody", "Earth", "ICRF", "ICRF"):
        raise ValueError(
            "Supply a supported Earth trajectory or explicitly define a replacement design orbit"
        )
    # STK Earth-centered ICRF axes realize GCRF. Element angles in degrees, perigee radius in m.
    e = float(props["Eccentricity"])
    nu = math.radians(float(props["TrueAnomaly"]))
    eccentric = math.atan2(math.sqrt(1 - e * e) * math.sin(nu), e + math.cos(nu))
    return Satellite(
        name=name,
        orbit=Orbit(
            frame="GCRS",
            epoch=utc(props["EphemEpoch"]),
            semimajor_axis_km=float(props["RadiusOfPerigee"]) / (1000 * (1 - e)),
            eccentricity=e,
            inclination_deg=float(props["Inclination"]),
            ascending_node_deg=float(props["RightAscension"]) % 360,
            argument_of_periapsis_deg=float(props["ArgOfPerigee"]) % 360,
            mean_anomaly_deg=math.degrees(eccentric - e * math.sin(eccentric)) % 360,
        ),
    )


def object_id(path: str) -> str:
    return "stk_" + hashlib.sha256(path.casefold().encode()).hexdigest()[:20]


def fixed_sensor(source: SourceObject, parent: Candidate) -> Sensor:
    f = source.fields
    if not source.parent or not (parent.facility or parent.satellite):
        raise ValueError("Resolve the parent platform first")
    if parent.satellite and parent.source.fields.get("Attitude") != "ECIVVLH zero azimuth":
        raise ValueError("Parent attitude requires an explicit mount-frame conversion")
    if f.get("Pointing") != "Fixed" or f.get("AccessReviewed") != "Yes":
        raise ValueError("Review pointing targets, constraints and mount offsets")
    x, y, z, w = [float(f[tag]) for tag in ("Qx", "Qy", "Qz", "Qs")]
    if abs(x * x + y * y + z * z + w * w - 1) > 1e-8:
        raise ValueError("Invalid unit pointing quaternion")
    first, second, up = 2 * (x * z + w * y), -2 * (y * z - w * x), 1 - 2 * (x * x + y * y)
    tilt = math.acos(max(-1, min(1, up)))
    bearing = math.atan2(second, first) if math.hypot(first, second) > 1e-12 else 0
    rectangle = None
    if f.get("Pattern") == "SimpleCone":
        half = float(f["ConeAngle"])
    elif f.get("Pattern") == "Rectangular":
        half = float(f["SideToSideAngle"])
        height = float(f["UpDownAngle"])
        if half != height:
            raise ValueError(
                "Confirm the sensor X/Y width convention for an asymmetric STK rectangle"
            )
        # Sensor +X expressed in the native first/second/up basis.
        hx, hy, hz = 1 - 2 * (y * y + z * z), -2 * (x * y + w * z), 2 * (x * z - w * y)
        side = -math.sin(bearing) * hx + math.cos(bearing) * hy
        top = (
            math.cos(tilt) * (math.cos(bearing) * hx + math.sin(bearing) * hy) - math.sin(tilt) * hz
        )
        rectangle = Rectangle(
            vertical_half_angle_deg=height, roll_deg=math.degrees(math.atan2(top, side))
        )
    else:
        raise ValueError("Unsupported sensor pattern")
    return Sensor(
        name=source.name,
        platform=source.parent,
        mount=Mount(
            mode="fixed",
            half_angle_deg=half,
            tilt_deg=math.degrees(tilt),
            bearing_deg=math.degrees(bearing) % 360,
            steering_limit_deg=0,
            rectangle=rectangle,
        ),
    )


def state_series(text: str, *, choose_linear: bool = False) -> StateSeries:
    block = section(text, "Ephemeris")
    if (field(block, "CentralBody"), field(block, "CoordinateSystem")) != ("Earth", "ICRF"):
        raise ValueError("Tabulated ephemeris requires Earth-centered ICRF position and velocity")
    if field(block, "TimeFormat") not in {"", "EpSec"} or re.search(
        r"(?im)^\s*BEGIN\s+SegmentBoundaryTimes", block
    ):
        raise ValueError("Segmented or non-epoch-second ephemeris requires review")
    method = field(block, "InterpolationMethod") or "Lagrange"
    order = field(block, "InterpolationSamplesM1") or field(block, "InterpolationOrder") or "5"
    if (method, order) != ("Lagrange", "1") and not (
        choose_linear and method in {"Lagrange", "Hermite", "OnePt"}
    ):
        raise ValueError(
            "Source interpolation is "
            + method
            + " of order "
            + order
            + ". Supply a first-order Lagrange export for linear interpolation."
        )
    scale = {"Meters": 1.0, "Kilometers": 1000.0, "": 1.0}.get(field(block, "DistanceUnit"))
    if scale is None:
        raise ValueError("Unsupported ephemeris distance unit")
    records = re.split(r"(?im)^\s*EphemerisTimePosVel\s*$", block)
    if len(records) != 2:
        raise ValueError("Supply EphemerisTimePosVel data")
    rows: list[list[float]] = []
    for line in records[1].splitlines():
        values = line.split("#")[0].split()
        if not values:
            continue
        if len(values) != 7 or len(rows) >= 40000:
            raise ValueError("Unsupported ephemeris row layout or length")
        rows.append([float(values[0]), *(float(v) * scale for v in values[1:])])
    if field(block, "NumberOfEphemerisPoints") and int(
        field(block, "NumberOfEphemerisPoints")
    ) != len(rows):
        raise ValueError("Ephemeris row count differs from the declared count")
    return StateSeries(
        frame="GCRS",
        epoch=utc(field(block, "ScenarioEpoch")),
        interpolation="linear",
        units="m,m/s",
        rows=rows,
    )


def preview_stk(sources: Mapping[str, bytes], *, choose_linear: bool = False) -> ImportPreview:
    objects: dict[str, Candidate] = {}
    files = unpack(sources)
    common = posixpath.commonpath([posixpath.dirname(p) for p in files])
    if common:
        files = {posixpath.relpath(p, common): raw for p, raw in files.items()}
    supplied = {p.casefold(): p for p in files}
    attached_series: dict[str, list[str]] = defaultdict(list)
    names: dict[tuple[str, str], list[str]] = defaultdict(list)
    children: list[tuple[str, str, str]] = []
    notices = [
        "Graphics, scripts, custom components and external resources are omitted. Review each object before running a study."
    ]
    scenario_name = "Imported STK study"
    interval = None
    if sum(PurePosixPath(p).suffix.lower() == ".sc" for p in files) > 1:
        raise invalid("Select files for one STK scenario at a time")
    for path, raw in sorted(files.items()):
        file = PurePosixPath(path)
        kind = OBJECT_TYPES[file.suffix.lower()]
        key = object_id(path)
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
        header = re.match(r"stk\.v\.(\d+)\.\d+[ \t]*\r?\n", text, re.I)
        name = (field(section(text, kind), "Name") or file.stem)[:150]
        names[(kind.casefold(), name.casefold())].append(key)
        props: dict[str, str] = {}
        notes: list[str] = []
        ground = None
        satellite = None
        try:
            if (
                not header
                or not (
                    header[1] in {"11", "12", "13"}
                    or (kind == "Ephemeris" and 4 <= int(header[1]) <= 13)
                )
                or not section(text, kind)
            ):
                raise ValueError("Unrecognized object encoding, format version or object block")
            props["FileVersion"] = header[0].strip()
            props["WrittenBy"] = field(text, "WrittenBy")[:80]
            for match in re.finditer(
                r"(?ims)^[ \t]*Class[ \t]+(\w+)[ \t]*\r?$(.*?)^[ \t]*END[ \t]+Class\b",
                section(text, "SubObjects"),
            ):
                for row in match[2].splitlines():
                    if row.strip():
                        children.append((key, match[1], row.strip().strip('"')[:150]))
            if kind == "Scenario":
                scenario_name = name
                block = section(text, "Interval")
                interval = Interval(start=utc(field(block, "Start")), end=utc(field(block, "Stop")))
                notes.append(
                    "UTC interval imported. Studio uses its own pinned Earth orientation data."
                )
            elif kind in GROUND:
                centroid = section(text, "CentroidPosition")
                for prop in (
                    "CentralBody",
                    "DisplayCoords",
                    "EcfLatitude",
                    "EcfLongitude",
                    "EcfAltitude",
                    "UseTerrainInfo",
                    "DisplayAltRef",
                ):
                    if value := field(centroid, prop):
                        props[prop] = value[:120]
                constraints = section(text, "AccessConstraints")
                if field(section(text, "Refraction"), "UseRefractionInAccess").lower() in {
                    "yes",
                    "on",
                    "true",
                }:
                    raise ValueError("Active atmospheric refraction requires review")
                ground = ground_model(name, props, constraints)
                ground = ground.model_copy(update={"role": kind})
                notes.append(
                    "Earth WGS 84 point geometry. Minimum elevation "
                    + str(ground.minimum_elevation_deg)
                    + "°."
                    + (
                        " Studio applies the local horizon where no STK elevation mask is present."
                        if not field(constraints, "ElevationAngle")
                        else ""
                    )
                )
            elif kind == "Satellite":
                vehicle = section(text, "VehiclePath")
                attitude = section(text, "Attitude")
                if (
                    len(re.findall(r"(?im)^\s*BEGIN\s+Profile\s*$", attitude)) == 1
                    and field(section(attitude, "Profile"), "Name") == "ECIVVLH"
                    and float(field(section(attitude, "ECIVVLH"), "Azimuth") or "nan") == 0
                    and field(section(attitude, "Trajectory"), "Enabled").lower()
                    not in {"on", "true", "yes"}
                ):
                    props["Attitude"] = "ECIVVLH zero azimuth"
                props["CentralBody"] = field(vehicle, "CentralBody")
                method = re.search(
                    r"(?im)^[ \t]*BEGIN[ \t]+(TwoBody|J\dPerturbation|SGP4|HPOP|External|Astrogator|LOP|GreatArc)\b",
                    vehicle,
                )
                props["Propagator"] = method[1] if method else "Unrecognized"
                for tag in (
                    "EphemEpoch",
                    "RadiusOfPerigee",
                    "Inclination",
                    "Eccentricity",
                    "ArgOfPerigee",
                    "RightAscension",
                    "TrueAnomaly",
                    "OrbElemCoordSys",
                    "PropagationCoordSys",
                ):
                    if value := field(section(vehicle, props["Propagator"]), tag):
                        props[tag] = value[:120]
                if section(text, "AccessConstraints").strip():
                    notes.append(
                        "Review satellite access constraints before defining a replacement."
                    )
                    if re.search(
                        r"(?im)^\s*(?!LineOfSight\b)\w+[^\n]*(?:IncludeIntervals|ExcludeIntervals)",
                        section(text, "AccessConstraints"),
                    ):
                        raise ValueError("Additional satellite constraints require review")
                external = section(vehicle, "External")
                if external and (reference := field(external, "Filename")):
                    ref = reference.replace("\\", "/")
                    if ref.startswith("/") or ":" in ref or ".." in ref.split("/"):
                        raise ValueError("Supply a relative ephemeris reference within the study")
                    resolved = supplied.get(str(file.parent / ref).casefold())
                    if not resolved or not resolved.lower().endswith(".e"):
                        raise ValueError("Referenced ephemeris file is missing from the upload")
                    satellite = Satellite(
                        name=name,
                        orbit=state_series(
                            files[resolved].decode("utf-8-sig"), choose_linear=choose_linear
                        ),
                    )
                    attached_series[resolved].append(key)
                    props["EphemerisFile"] = resolved
                    notes.append("Imported the supplied linear ICRF ephemeris.")
                elif props["Propagator"] == "SGP4":
                    lines = re.findall(r"(?m)^[ \t]*([12] [^\r\n]{67})[ \t]*\r?$", vehicle)
                    if len(lines) != 2:
                        raise ValueError("Supply one complete TLE pair for the SGP4 trajectory")
                    satellite = Satellite(
                        name=name, orbit=TLE(frame="TEME", line1=lines[0], line2=lines[1])
                    )
                    notes.append("Single TLE imported for SGP4 in TEME.")
                elif props["Propagator"] != "TwoBody" and section(text, "Ephemeris"):
                    satellite = Satellite(
                        name=name, orbit=state_series(text, choose_linear=choose_linear)
                    )
                    notes.append(
                        "Saved Earth-centered ICRF ephemeris, linear interpolation, no extrapolation."
                    )
                else:
                    satellite = orbit_model(name, props)
                    notes.append(
                        "Earth-centered ICRF two-body elements mapped to the Studio GCRS design orbit."
                    )
            elif kind == "Sensor":
                constraints = section(text, "AccessConstraints")
                accepted = {
                    "FieldOfView IncludeIntervals",
                    "LineOfSight IncludeIntervals",
                    "UsePreferredMaxStep No",
                }
                allowed = all(
                    " ".join(line.split()) in accepted
                    or line.strip().startswith("PreferredMaxStep ")
                    for line in constraints.splitlines()
                    if line.strip()
                )
                if (
                    allowed
                    and field(section(text, "Pattern"), "DetailedTerrainHorizon").lower()
                    not in {"on", "yes", "true"}
                    and field(section(text, "Refraction"), "UseRefractionInAccess").lower()
                    not in {"on", "yes", "true"}
                    and not section(text, "VertexOffset").strip()
                ):
                    props["AccessReviewed"] = "Yes"
                for block in ("Pattern", "Pointing"):
                    style = re.search(r"(?im)^[ \t]*BEGIN[ \t]+(\w+)", section(text, block))
                    if style:
                        props[block] = style[1]
                        for tag in (
                            "ConeAngle",
                            "UpDownAngle",
                            "SideToSideAngle",
                            "PointingMethod",
                            "Qx",
                            "Qy",
                            "Qz",
                            "Qs",
                        ):
                            if value := field(section(text, block), tag):
                                props[tag] = value[:120]
                notes.append("Confirm the parent, pattern and pointing in the Studio mount frame.")
                if props.get("Pointing") == "Targeted":
                    targeted = section(text, "Targeted")
                    targets = section(targeted, "AssignedTargets").strip().splitlines()
                    if len(targets) == 1:
                        props["AssignedTarget"] = targets[0].strip()[:300]
                    for tag in (
                        "TargetMode",
                        "TrackingMode",
                        "AberrationType",
                        "UseTargetSchedule",
                        "UseTrackControl",
                    ):
                        props[tag] = field(targeted, tag)[:80]
                    notes.append(
                        "Review light-time, aberration and scheduling before adopting ideal geometric tracking."
                    )
            else:
                satellite = Satellite(
                    name=name, orbit=state_series(text, choose_linear=choose_linear)
                )
                notes.append(
                    "Imported as a satellite with Earth-centered ICRF linear ephemeris in metres and m/s."
                )
            if satellite and isinstance(satellite.orbit, StateSeries):
                original = section(
                    files[props["EphemerisFile"]].decode("utf-8-sig")
                    if "EphemerisFile" in props
                    else text,
                    "Ephemeris",
                )
                props["SourceInterpolation"] = (
                    (field(original, "InterpolationMethod") or "Lagrange")
                    + " / "
                    + (
                        field(original, "InterpolationSamplesM1")
                        or field(original, "InterpolationOrder")
                        or "5"
                    )
                )
                if choose_linear and props["SourceInterpolation"] != "Lagrange / 1":
                    notes.append(
                        "User selected linear interpolation between saved states in place of the source method. Accuracy between samples needs review."
                    )
        except (ValueError, KeyError, ZeroDivisionError, OverflowError) as exc:
            notes.append(
                str(exc)[:400]
                if not isinstance(exc, ValidationError)
                else "Source values are outside the supported model limits"
            )
        objects[key] = Candidate(
            source=SourceObject(
                name=name,
                file=path,
                kind=kind,
                sha256=hashlib.sha256(raw).hexdigest(),
                fields=props,
                notes=notes,
            ),
            facility=ground,
            satellite=satellite,
        )

    parents: dict[str, list[str]] = defaultdict(list)
    for path, owners in attached_series.items():
        i = object_id(path)
        entry = objects[i]
        objects[i] = Candidate(
            source=entry.source.model_copy(
                update={
                    "parent": owners[0] if len(owners) == 1 else None,
                    "notes": [
                        "Ephemeris used by " + str(len(owners)) + " satellite(s) in this study."
                    ],
                }
            )
        )
    for parent, child_kind, child_name in children:
        matches = names.get((child_kind.casefold(), child_name.casefold()), [])
        if len(matches) == 1:
            parents[matches[0]].append(parent)
            continue
        key = object_id(parent + "/" + child_kind + "/" + child_name)
        objects[key] = Candidate(
            source=SourceObject(
                name=child_name,
                kind=child_kind,
                parent=parent,
                file="",
                sha256="",
                notes=[
                    "Ambiguous source name"
                    if matches
                    else "Referenced object file missing or unsupported"
                ],
            )
        )
    for key, owners in parents.items():
        src = objects[key].source
        update = (
            {"parent": owners[0]}
            if len(owners) == 1
            else {"notes": [*src.notes, "Choose between multiple possible parents"]}
        )
        objects[key] = objects[key].model_copy(update={"source": src.model_copy(update=update)})
    for key, entry in list(objects.items()):
        src = entry.source
        assigned = src.fields.get("AssignedTarget", "").split("/")
        if len(assigned) == 2:
            linked = names.get((assigned[0].casefold(), assigned[1].casefold()), [])
            if len(linked) == 1:
                src = src.model_copy(update={"target": linked[0]})
                objects[key] = entry.model_copy(update={"source": src})
        if src.kind == "Sensor" and src.parent and src.parent in objects:
            try:
                sensor = fixed_sensor(src, objects[src.parent])
                objects[key] = Candidate(
                    source=src.model_copy(
                        update={
                            "notes": [
                                "Fixed pointing quaternion converted in the parent mount frame."
                            ]
                        }
                    ),
                    sensor=sensor,
                )
            except (KeyError, ValueError) as exc:
                objects[key] = Candidate(
                    source=src.model_copy(update={"notes": [*src.notes, str(exc)[:200]]})
                )
    return ImportPreview(name=scenario_name, interval=interval, objects=objects, notices=notices)


def apply_stk(
    preview: ImportPreview,
    *,
    base: Scenario | None = None,
    name: str | None = None,
    interval: Interval | None = None,
    namespace: str = "",
) -> Scenario:
    """Construct and validate a full copy. Re-imports preserve edited objects and reject changed sources."""
    span = base.interval if base else interval or preview.interval
    if span is None:
        raise invalid("Choose UTC start and end times for these objects")
    scenario: dict[str, Any] = (
        base.model_dump()
        if base
        else dict(
            name=name or preview.name,
            interval=span.model_dump(),
            model_version="1",
            sources={},
            facilities={},
            satellites={},
            sensors={},
            analyses={},
        )
    )
    scenario["scenario_version"] = (
        "4" if scenario.get("model_version") == "4" else "3" if scenario.get("engineering") else "2"
    )
    occupied = set().union(
        *(scenario[group] for group in ("facilities", "satellites", "sensors", "analyses"))
    )
    remap = {key: object_id(namespace + "|" + key) if namespace else key for key in preview.objects}
    for original, entry in preview.objects.items():
        key = remap[original]
        source = entry.source
        if source.parent:
            source = source.model_copy(update={"parent": remap.get(source.parent, source.parent)})
        if source.target:
            source = source.model_copy(update={"target": remap.get(source.target, source.target)})
        old = scenario["sources"].get(key)
        if old is not None:
            if (
                old["sha256"] != source.sha256
                or old["file"] != source.file
                or old["parent"] != source.parent
            ):
                raise invalid(
                    "Conflicting source for "
                    + source.name
                    + ". Set an import group name to keep both revisions."
                )
            continue
        if key in occupied:
            raise invalid("Existing native object ID conflicts with " + entry.source.name)
        scenario["sources"][key] = source.model_dump()
        for group, obj in (
            ("facilities", entry.facility),
            ("satellites", entry.satellite),
            ("sensors", entry.sensor),
        ):
            if obj:
                scenario[group][key] = obj.model_dump()
                if isinstance(obj, Sensor):
                    scenario[group][key]["platform"] = remap[obj.platform]
    return Scenario.model_validate(scenario)
