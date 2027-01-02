"""Read-only datasets from a completed study. No formula evaluation or implicit reruns."""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field

from ..contracts import Contract
from .routes import time_delta

if TYPE_CHECKING:
    from .decisions import Case

Row = dict[str, Any]
LABELS = {
    "coverage": "Target coverage",
    "changes": "Access gained and lost",
    "windows": "Usable windows",
    "geometric": "Geometric windows",
    "gaps": "Blackouts",
    "union": "Combined access",
    "samples": "Sensor geometry and performance",
    "state": "Platform state and attitude",
    "relative": "Relative geometry",
    "timeline": "Access and cumulative time",
    "planning": "Scheduling totals",
    "tasks": "Scheduled tasks",
    "rejections": "Rejected requests",
    "resources": "Battery and storage",
    "verification": "Engineering convergence",
    "residuals": "Reference residuals",
    "delivery": "Data delivery",
    "campaign": "Campaign variants",
    "requirements": "Requirement assessment",
    "links": "Contact capacity",
    "objectives": "Design objectives",
}
UNITS = {
    "seconds": "s",
    "s": "s",
    "min": "min",
    "m": "m",
    "km": "km",
    "deg": "deg",
    "percent": "%",
    "mb": "MB",
    "wh": "Wh",
    "w": "W",
    "px": "px",
    "db": "dB",
    "dbm": "dBm",
    "mps": "m/s",
    "mbps": "Mbit/s",
    "deg_s": "deg/s",
    "rad": "rad",
}
SCALES = {
    "s": ("time", 1.0),
    "min": ("time", 60.0),
    "h": ("time", 3600.0),
    "m": ("length", 1.0),
    "km": ("length", 1000.0),
    "deg": ("angle", 1.0),
    "rad": ("angle", 180 / math.pi),
    "MB": ("data", 1.0),
    "GB": ("data", 1000.0),
    "Wh": ("energy", 1.0),
    "kWh": ("energy", 1000.0),
    "m/s": ("speed", 1.0),
    "km/h": ("speed", 1 / 3.6),
    "%": ("fraction", 1.0),
    "fraction": ("fraction", 100.0),
}


def unit(name: str) -> str:
    if name.endswith("_deg_s"):
        return "deg/s"
    if name == "mb":
        return "MB"
    if name == "percent":
        return "%"
    if name in ("time", "start", "end", "stop", "deadline", "completion_utc"):
        return "UTC"
    if name in ("begin", "end_offset"):
        return "s"
    return next((v for k, v in UNITS.items() if name.endswith("_" + k)), "")


def factor(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if a not in SCALES or b not in SCALES or SCALES[a][0] != SCALES[b][0]:
        raise ValueError(f"Cannot convert {a or 'unitless'} to {b}")
    return SCALES[a][1] / SCALES[b][1]


class DataProvider(Contract):
    id: str
    name: str
    version: str = "1"
    fields: dict[str, str]
    types: dict[str, str]
    frame: str
    time_basis: str
    source: str
    limitation: str
    rows: int


class Derived(Contract):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,60}$")
    left: str
    op: Literal["+", "-", "*", "/", "moving_mean", "cumulative", "integrate"]
    right: str | float = 1.0


class DataQuery(Contract):
    provider: str
    version: Literal["1"] = "1"
    columns: list[str] = Field(default_factory=list)
    where: dict[str, list[str]] = Field(default_factory=dict)
    units: dict[str, str] = Field(default_factory=dict)
    aliases: dict[str, str] = Field(default_factory=dict)
    start: str | None = None
    end: str | None = None
    step_s: float | None = Field(default=None, gt=0)
    derived: list[Derived] = Field(default_factory=list, max_length=12)
    group: list[str] = Field(default_factory=list)
    statistic: Literal[
        "raw",
        "min",
        "max",
        "mean",
        "sum",
        "rms",
        "std",
        "percentile",
        "count",
        "above_s",
        "below_s",
        "integral",
        "compliance_pct",
    ] = "raw"
    field: str = ""
    threshold: float = 0.0
    percentile: float = Field(default=50, ge=0, le=100)
    precision: int | None = Field(default=None, ge=0, le=15)
    delimiter: Literal[",", ";", "\t", "|"] = ","


def datasets(c: Case, requested: str = "") -> dict[str, list[Row]]:
    r = c.report
    ds: dict[str, list[Row]] = {k: [] for k in LABELS}
    if not r:
        return ds
    for key, source in (("verification", "verification_rows"), ("residuals", "residual_rows")):
        if source in c._checks_data:
            ds[key] = c._checks_data[source]
        else:
            ds.pop(key, None)
    s = r["scenario"]
    span = s["analyses"][r["analysis_id"]]["interval"] or s["interval"]
    for target, v in r["coverage"]["steps"]["coverage"]["output"]["targets"].items():
        if v is None:
            continue
        ds["coverage"].append(
            dict(
                target=target,
                covered_seconds=v["covered_seconds"],
                percent=v["percent"],
                longest_gap_seconds=v["longest_gap_seconds"],
                passes=len(v["covered"]),
            )
        )
        total = 0.0
        for name, col in (("gaps", "gaps"), ("union", "covered")):
            for w in v[col]:
                ds[name].append(
                    dict(target=target, **w, duration_s=time_delta(w["start"], w["end"]))
                )
        ds["timeline"].append(dict(target=target, time=span["start"], cumulative_s=0.0))
        for w in v["covered"]:
            ds["timeline"].append(dict(target=target, time=w["start"], cumulative_s=total))
            total += time_delta(w["start"], w["end"])
            ds["timeline"].append(dict(target=target, time=w["end"], cumulative_s=total))
        ds["timeline"].append(dict(target=target, time=span["end"], cumulative_s=total))
    for key, pair in r["pairs"].items():
        out = r["result"]["steps"][key]["output"]
        sid = pair["sensor"]
        ids = dict(**pair, platform=s["sensors"][sid]["platform"])
        for name, windows in (
            ("windows", out["windows"]),
            ("geometric", out.get("geometric_windows", out["windows"])),
        ):
            ds[name].extend({**ids, **w} for w in windows)
        for sample in out["samples"] if requested in ("", "samples") else []:
            row = {
                **ids,
                **{k: v for k, v in sample.items() if not isinstance(v, (list, dict))},
                **sample.get("metrics", {}),
            }
            row.update({"margin_" + k: v for k, v in sample.get("margins", {}).items()})
            ds["samples"].append(row)
        if out.get("capacity_mb") is not None:
            radio = s["engineering"]["sensors"][sid]["radio"]
            ds["links"].append(
                dict(**ids, capacity_mb=out["capacity_mb"], rate_mbps=radio["rate_mbps"])
            )
    if c.comparison:
        diff = c.comparison["result"]["steps"]["compare"]["output"]["targets"]
        ds["changes"] = [dict(target=k, **v) for k, v in sorted(diff.items()) if v is not None]
    ds["state"] = c.states
    ds["relative"] = c.relative
    p = c.schedule
    if p:
        ds["planning"] = [{k: v for k, v in p.items() if type(v) in (int, float)}]
        ds["tasks"] = [
            {
                **{k: v for k, v in z.items() if k not in ("begin", "end")},
                "duration_s": z["end"] - z["begin"],
                "volume_mb": z["mb"],
            }
            for z in p["tasks"]
        ]
        ds["rejections"] = [dict(request=k, reason=v) for k, v in p["rejected"].items()]
        for pid, trace in p["resources"].items():
            power = s["engineering"]["platforms"][pid].get("power")
            for t in trace:
                row = dict(platform=pid, **t)
                storage = s["engineering"]["platforms"][pid].get("storage")
                if storage and t.get("storage_mb") is not None and storage["capacity_mb"]:
                    row["storage_percent"] = 100 * t["storage_mb"] / storage["capacity_mb"]
                if power:
                    elapsed = time_delta(span["start"], t["time"])
                    row["generation_w"] = t.get(
                        "generation_w",
                        next(
                            (w for x, w in reversed(power["generation_profile"]) if x <= elapsed),
                            power["generation_w"],
                        ),
                    )
                    row["load_w"] = power["idle_w"] + sum(
                        (s["engineering"]["sensors"].get(z["sensor"]) or {}).get("active_w", 0)
                        for z in p["tasks"]
                        if z["platform"] == pid and z["begin"] <= elapsed < z["end"]
                    )
                ds["resources"].append(row)
        for k, v in p["deliveries"].items():
            req = s["engineering"]["requests"][k]
            task = next(z for z in p["tasks"] if z["request"] == k and not z["transfer"])
            ds["delivery"].append(
                dict(
                    request=k,
                    deadline=req["deadline"],
                    latency_s=time_delta(task["stop"], v["completion_utc"])
                    if v["complete"]
                    else None,
                    **v,
                )
            )
    ds["campaign"] = [
        {"variant": z["index"], **z["draws"], **z.get("metrics", {}), "error": z.get("error")}
        for z in c.batch.get("runs", [])
    ]
    ds.update({k: v.rows for k, v in c.model_results.items()})
    ds["requirements"] = c.checks
    ds["objectives"] = c.objectives
    return ds


def describe(name: str, rows: list[Row], case: Case | None = None) -> DataProvider:
    if case and name in case.model_results:
        result = case.model_results[name]
        decl = result.declaration
        pin = result.selection.identity
        props = decl["output"]["properties"]
        fields = {k: spec.get("unit", "") for k, spec in props.items()}
        output_types = {
            k: {"integer": "number", "string": "text"}.get(t, t)
            for k, spec in props.items()
            for t in [next(v["type"] for v in spec.get("anyOf", [spec]) if v["type"] != "null")]
        }
        for key in (
            "request",
            "receiver",
            "platform",
            "reason",
            "acquisition_start",
            "acquisition_end",
            "completion_utc",
            "deadline",
            "collected_mb",
            "delivered_mb",
            "complete",
            "version",
        ):
            fields[key] = (
                "UTC"
                if key in ("acquisition_start", "acquisition_end", "completion_utc", "deadline")
                else unit(key)
            )
            output_types[key] = (
                "boolean" if key == "complete" else "number" if key.endswith("_mb") else "text"
            )
        return DataProvider(
            id=name,
            name=decl["description"],
            fields=fields,
            types=output_types,
            frame="Object IDs",
            time_basis="UTC",
            source=f"{pin.distribution} {pin.distribution_version} / {pin.id} {pin.version}",
            limitation=" ".join(decl["limitations"]),
            rows=len(rows),
        )
    types: dict[str, str] = {}
    for row in rows:
        for k, v in row.items():
            if v is not None and k not in types:
                types[k] = (
                    "number"
                    if type(v) in (int, float)
                    else "boolean"
                    if type(v) is bool
                    else "text"
                )
    for row in rows:
        for k in row:
            types.setdefault(k, "unknown")
    fields = {k: unit(k) for k in types}
    frame = "ITRS / WGS 84" if name in ("state", "relative", "samples") else "Object IDs"
    return DataProvider(
        id=name,
        name=LABELS[name],
        fields=fields,
        types=types,
        frame=frame,
        source="Stored " + name,
        time_basis="UTC" if "UTC" in fields.values() else "Study interval",
        limitation=(
            "Finite sampling. No extrapolation."
            if rows
            else "No matching model output or events in this run."
        ),
        rows=len(rows),
    )


def list_providers(case: Case) -> list[DataProvider]:
    return [describe(k, v, case) for k, v in datasets(case).items()]


def number(v: Any) -> bool:
    return type(v) in (float, int) and math.isfinite(v)


def aggregate(rows: list[Row], q: DataQuery) -> float | None:
    import numpy as np

    vals = [r.get(q.field) for r in rows]
    stat = q.statistic
    if stat == "count":
        return float(len(rows))
    if not vals or not all(number(v) for v in vals):
        return None
    x = np.asarray(vals, dtype=float)
    if stat == "raw":
        return float(x[0]) if len(x) == 1 else None
    if stat == "percentile":
        return float(np.percentile(x, q.percentile))
    if stat == "rms":
        return float(np.sqrt(np.mean(x * x)))
    if stat == "compliance_pct":
        return float(100 * np.mean(x >= q.threshold))
    if stat in ("above_s", "below_s", "integral"):
        total = 0.0
        for a, b in zip(rows, rows[1:], strict=False):
            dt = time_delta(a["time"], b["time"])
            if dt < 0:
                raise ValueError("Group distinct time series before integration")
            first, last = a[q.field], b[q.field]
            if stat == "integral":
                total += dt * (first + last) / 2
            else:
                u, v = first - q.threshold, last - q.threshold
                if stat == "below_s":
                    u, v = -u, -v
                if min(u, v) >= 0 and max(u, v) > 0:
                    total += dt
                elif max(u, v) > 0:
                    total += dt * max(u, v) / abs(u - v)
        return total if len(rows) > 1 else None
    return float(getattr(np, stat)(x))


def stamp(v: str) -> datetime:
    dt = datetime.fromisoformat(v)
    if dt.tzinfo is None or dt.utcoffset() != timedelta(0):
        raise ValueError("Use UTC for time filters")
    return dt


def interpolate(rows: list[Row], q: DataQuery) -> list[Row]:
    if not q.step_s or len(rows) < 2:
        return rows
    start = stamp(q.start or rows[0]["time"])
    stop = stamp(q.end or rows[-1]["time"])
    step = q.step_s
    count = math.floor((stop - start).total_seconds() / step)
    if count > 200000 or step < 1e-6:
        raise ValueError("Reduce resampling workload")
    result = []
    j = 0
    times = [stamp(r["time"]) for r in rows]
    for i in range(count + 1):
        t = start + timedelta(seconds=i * step)
        if t < times[0] or t > times[-1]:
            continue
        while j + 1 < len(rows) and times[j + 1] <= t:
            j += 1
        row = rows[j].copy()
        if times[j] != t:
            frac = (t - times[j]) / (times[j + 1] - times[j])
            for k, v in row.items():
                other = rows[j + 1].get(k)
                if number(v) and number(other):
                    delta = other - v
                    if k.endswith(("azimuth_deg", "longitude_deg", "yaw_deg")):
                        delta = (delta + 180) % 360 - 180
                    row[k] = v + frac * delta
                elif k not in ("sensor", "target", "platform"):
                    row[k] = None
            row["time"] = t.isoformat().replace("+00:00", "Z")
        row["interpolated"] = times[j] != t
        result.append(row)
    return result


def derive(rows: list[Row], d: Derived, units: dict[str, str]) -> None:
    a = units[d.left]
    b = units[d.right] if isinstance(d.right, str) else ""
    if d.name in units:
        raise ValueError("Use a new field name")
    if d.op in ("+", "-") and isinstance(d.right, str) and a != b:
        raise ValueError("Convert to compatible units before arithmetic")
    if d.op == "moving_mean" and (
        not number(d.right) or not 1 <= float(d.right) <= 10000 or int(d.right) != d.right
    ):
        raise ValueError("Enter a positive window length in samples")
    units[d.name] = a
    if d.op == "integrate":
        units[d.name] = a + "·s"
    if d.op in ("*", "/") and b:
        units[d.name] = "" if d.op == "/" and a == b else (a or "1") + d.op + b
    total = 0.0
    invalid = False
    for i, row in enumerate(rows):
        x: Any = row.get(d.left)
        y: Any = row.get(d.right) if isinstance(d.right, str) else d.right
        val = None
        if d.op in ("integrate", "cumulative") and not number(x):
            invalid = True
        if number(x) and number(y) and not invalid:
            if d.op == "moving_mean":
                window: list[Any] = [r.get(d.left) for r in rows[max(0, i - int(y) + 1) : i + 1]]
                if all(number(n) for n in window):
                    val = sum(window) / len(window)
            elif d.op in ("integrate", "cumulative"):
                if d.op == "cumulative":
                    total += x
                elif i:
                    total += (
                        (x + rows[i - 1][d.left]) * time_delta(rows[i - 1]["time"], row["time"]) / 2
                    )
                val = total
            elif d.op == "+":
                val = x + y
            elif d.op == "-":
                val = x - y
            elif d.op == "*":
                val = x * y
            elif y:
                val = x / y
        if val is not None and not number(val):
            raise ValueError("Calculated value out of range")
        row[d.name] = val


def query_data(case: Case, q: DataQuery) -> Row:
    if case.report.get("detail") == "summary" and q.provider in {"state", "relative", "samples"}:
        raise ValueError("This dataset requires Full detail. Rerun the design in Full.")
    data = datasets(case, q.provider)
    if q.provider not in data:
        raise ValueError("Unknown provider")
    source = data[q.provider]
    desc = describe(q.provider, source, case)
    units = desc.fields.copy()
    for bound in (q.start, q.end):
        if bound is not None:
            stamp(bound)
    if q.start and q.end and stamp(q.end) < stamp(q.start):
        raise ValueError("Start must precede end")
    if q.step_s and q.provider not in ("samples", "state", "relative", "timeline"):
        raise ValueError("Only continuous sample series can be resampled")
    if q.provider in {"requirements", "objectives"} and q.statistic not in ("count", "raw"):
        raise ValueError("Aggregate the underlying metric in one unit")
    if source and not set(q.where) <= units.keys():
        raise ValueError("Unknown filter field")
    if (q.start or q.end) and source and not ("time" in units or "start" in units):
        raise ValueError("This summary has no time axis")
    integrating = (
        q.step_s
        or q.statistic in {"above_s", "below_s", "integral"}
        or any(d.op == "integrate" for d in q.derived)
    )
    if integrating and set(q.where) - {"platform", "target", "sensor"}:
        raise ValueError("Select continuous object series before resampling or integrating")
    groups: dict[tuple[Any, ...], list[Row]] = defaultdict(list)
    for row in source:
        if any(vals and str(row.get(k)) not in vals for k, vals in q.where.items()):
            continue
        key = tuple(row.get(k) for k in ("platform", "sensor", "target"))
        groups[key].append(row.copy())
    rows = []
    output = units.copy()
    if q.step_s:
        estimate = sum(
            max(0, time_delta(q.start or g[0]["time"], q.end or g[-1]["time"]) / q.step_s) + 1
            for g in groups.values()
        )
        if estimate > 200000:
            raise ValueError("Reduce resampling workload")
    for group in groups.values():
        local = units.copy()
        samples = interpolate(group, q)
        if q.step_s:
            local["interpolated"] = ""
        filtered = []
        for row in samples:
            if q.start and stamp(row.get("time") or row.get("end") or row["stop"]) < stamp(q.start):
                continue
            if q.end and stamp(row.get("time") or row["start"]) > stamp(q.end):
                continue
            filtered.append(row)
        for k, u in q.units.items():
            if k not in local:
                raise ValueError(f"Unavailable field {k}")
            ratio = factor(local[k], u)
            for row in filtered:
                if number(row.get(k)):
                    row[k] *= ratio
            local[k] = u
        for expr in q.derived:
            if expr.left not in local or isinstance(expr.right, str) and expr.right not in local:
                raise ValueError("Unknown operand")
            if expr.op == "integrate" and "time" not in local:
                raise ValueError("Integration requires timed samples")
            derive(filtered, expr, local)
        output = local
        rows.extend(filtered)
    # Preserve selection coverage before an aggregate collapses its input rows.
    requested = {
        k: sorted(set(v))
        for k, v in q.where.items()
        if v and k in {"sensor", "target", "platform", "request"}
    }
    represented = {k: sorted({str(r[k]) for r in rows if r.get(k) is not None}) for k in requested}
    evaluated: dict[str, list[str]] = {}
    if (
        q.provider == "windows"
        and q.statistic == "count"
        and set(q.where) <= {"sensor", "target", "platform"}
    ):
        pairs = [
            p
            for p in case.report.get("pairs", {}).values()
            if all(str(p.get(k)) in ids for k, ids in requested.items())
        ]
        evaluated = {k: sorted({str(p[k]) for p in pairs if k in p}) for k in requested}
    missing = {
        k: sorted(diff)
        for k, v in requested.items()
        if (diff := set(v) - set(represented[k]) - set(evaluated.get(k, [])))
    }
    scope = dict(
        requested=requested,
        represented=represented,
        evaluated=evaluated,
        missing=missing,
        matching_rows=len(rows),
    )
    cols = q.columns or list(output)
    if rows and not set(cols + q.group) <= output.keys():
        raise ValueError("Unavailable field in selection")
    if q.statistic != "raw":
        if rows and q.statistic != "count" and q.field not in output:
            raise ValueError("Choose a numeric field")
        if q.statistic in ("above_s", "below_s", "integral") and (
            "time" not in output
            or len(groups) > 1
            and not {"target", "sensor", "platform"}.intersection(output).issubset(q.group)
        ):
            raise ValueError("Use one time series or group by all object IDs")
        by: dict[tuple[Any, ...], list[Row]] = defaultdict(list)
        for row in rows:
            by[tuple(row.get(k) for k in q.group)].append(row)
        if not by and not q.group:
            by[()] = []
        rows = [
            {**dict(zip(q.group, g, strict=True)), "value": aggregate(all_rows, q)}
            for g, all_rows in by.items()
        ]
        cols = [*q.group, "value"]
        output["value"] = {
            "count": "",
            "compliance_pct": "%",
            "above_s": "s",
            "below_s": "s",
            "integral": output.get(q.field, "") + "·s",
        }.get(q.statistic, output.get(q.field, ""))
    if any(
        isinstance(value, float) and not math.isfinite(value)
        for row in rows
        for value in row.values()
    ):
        raise ValueError("Numeric result out of range")
    names = [q.aliases.get(k, k) for k in cols]
    if any(not n.strip() for n in names) or len(set(names)) != len(names):
        raise ValueError("Duplicate output column")
    return {
        **(
            {"model": case.model_results[q.provider].model_dump(exclude={"rows", "inputs"})}
            if q.provider in case.model_results
            else {}
        ),
        "provider": desc.model_dump(),
        "query": q.model_dump(),
        "scope": scope,
        "units": {n: output.get(k, "") for n, k in zip(names, cols, strict=True)},
        "rows": [{n: r.get(k) for n, k in zip(names, cols, strict=True)} for r in rows],
    }
