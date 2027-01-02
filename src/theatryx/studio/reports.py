"""Portable artifacts derived from an immutable Studio run."""

import csv
import html
import io
import json
import zipfile
from datetime import datetime
from typing import Any

from ..contracts import Capability, Contract, NoParameters
from .coverage import CoverageResult, ranges
from .models import Interval


class ComparisonInputs(Contract):
    baseline: CoverageResult
    candidate: CoverageResult
    interval: Interval


class Difference(Contract):
    gained_seconds: float
    lost_seconds: float
    net_seconds: float


class Comparison(Contract):
    targets: dict[str, Difference | None]


def difference(inputs: ComparisonInputs, _: NoParameters) -> Comparison:
    targets: dict[str, Difference | None] = {}
    for target in inputs.baseline.targets.keys() | inputs.candidate.targets.keys():
        a = inputs.baseline.targets.get(target)
        b = inputs.candidate.targets.get(target)
        if a is None or b is None:
            targets[target] = None
            continue
        left = ranges(inputs.interval, a.covered).covered_seconds
        right = ranges(inputs.interval, b.covered).covered_seconds
        either = ranges(inputs.interval, [*a.covered, *b.covered]).covered_seconds
        targets[target] = Difference(
            gained_seconds=either - left, lost_seconds=either - right, net_seconds=right - left
        )
    return Comparison(targets=targets)


COMPARE = Capability(
    "studio.compare_coverage",
    "1",
    "Coverage change over a shared UTC interval",
    ComparisonInputs,
    NoParameters,
    Comparison,
    difference,
    ("Targets match by native scenario ID. Gained and lost times use interval set differences.",),
    ("Targets absent or unevaluated in either run have no comparison.",),
    ("tests/test_studio_import_release.py",),
    license_expression="Apache-2.0",
)


def engineering_changes(a: dict[str, Any], b: dict[str, Any]) -> list[dict[str, Any]]:
    """Compare executed pairs by identity, independent of generated step numbers."""

    def snapshot(report: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
        pairs = {}
        for key, pair in report["pairs"].items():
            step = report["result"]["steps"][key]
            pairs[pair["sensor"], pair["target"]] = {
                "package": step["package"],
                "version": step["version"],
                "parameters": step["parameters"],
                "bindings": step["bindings"],
            }
        return pairs

    before, after = snapshot(a), snapshot(b)
    missing = object()
    changes: list[dict[str, Any]] = []

    def compare(path: str, left: Any, right: Any, pairs: list[tuple[str, str]]) -> None:
        if left == right:
            return
        if isinstance(left, dict) and isinstance(right, dict):
            for key in sorted(left.keys() | right.keys()):
                compare(f"{path}.{key}", left.get(key, missing), right.get(key, missing), pairs)
            return
        unit = next(
            (
                u
                for u in (
                    "deg_s2",
                    "deg_s",
                    "mps",
                    "mbps",
                    "mhz",
                    "dbm",
                    "dbi",
                    "db",
                    "mb",
                    "wh",
                    "w",
                    "um",
                    "mm",
                    "ms",
                    "px",
                    "km",
                    "deg",
                    "m",
                    "s",
                    "arcsec",
                )
                if path.endswith("_" + u)
            ),
            None,
        )
        changes.append(
            {
                "field": path,
                "unit": unit,
                "before": None if left is missing else left,
                "after": None if right is missing else right,
                "change": "added"
                if left is missing
                else "removed"
                if right is missing
                else "modified",
                "pairs": [{"sensor": s, "target": t} for s, t in pairs],
            }
        )

    for pair in sorted(before.keys() | after.keys()):
        compare(
            f"pairs.{pair[0]}.{pair[1]}",
            before.get(pair, missing),
            after.get(pair, missing),
            [pair],
        )
    compare(
        "requests",
        (a["scenario"].get("engineering") or {}).get("requests", {}),
        (b["scenario"].get("engineering") or {}).get("requests", {}),
        [],
    )
    hashes = [r["result"]["input_sha256"] for r in (a, b)]

    def values(report: dict[str, Any]) -> dict[str, Any]:
        doc = report["scenario"]
        study = doc["analyses"][report["analysis_id"]]
        if doc.get("engineering"):
            from .engineering import bindings
            from .models import Scenario

            s = Scenario.model_validate(doc)
            resolved = {"interval": study["interval"] or doc["interval"]}
            for key, pair in report["pairs"].items():
                for port, value in bindings(s, pair["sensor"], pair["target"]).items():
                    ref = report["result"]["steps"][key]["bindings"][port].removeprefix("inputs.")
                    resolved[ref] = value
            return resolved
        return {
            "interval": study["interval"] or doc["interval"],
            **{"station_" + k: v["location"] for k, v in doc["facilities"].items()},
            **{"mount_" + k: v["mount"] for k, v in doc["sensors"].items()},
            **{
                "orbit_" + k: {"orbit": v["orbit"], "orientation": doc.get("earth_orientation")}
                for k, v in doc["satellites"].items()
            },
        }

    old, new = values(a), values(b)
    for key in sorted(hashes[0].keys() | hashes[1].keys()):
        if hashes[0].get(key) == hashes[1].get(key):
            continue
        affected = sorted(
            {
                pair
                for snapshot_data in (before, after)
                for pair, step in snapshot_data.items()
                if "inputs." + key in step["bindings"].values()
            }
        )
        compare(
            "inputs." + key,
            old[key] if key in hashes[0] else missing,
            new[key] if key in hashes[1] else missing,
            affected,
        )
    compare("environment", a["result"]["environment"], b["result"]["environment"], [])
    return changes


def compare_runs(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    from .. import Mission, run
    from ..mission import Step
    from . import studio_registry

    def interval(report: dict[str, Any]) -> Interval:
        scenario = report["scenario"]
        return Interval.model_validate(
            scenario["analyses"][report["analysis_id"]]["interval"] or scenario["interval"]
        )

    sa, sb = interval(a), interval(b)
    start = max((sa.start, sb.start), key=datetime.fromisoformat)
    end = min((sa.end, sb.end), key=datetime.fromisoformat)
    if datetime.fromisoformat(start) >= datetime.fromisoformat(end):
        raise ValueError("The runs have no shared UTC interval")
    data = {
        "interval": {"start": start, "end": end},
        "baseline": a["coverage"]["steps"]["coverage"]["output"],
        "candidate": b["coverage"]["steps"]["coverage"]["output"],
    }
    mission = Mission(
        schema_version="1",
        id="comparison",
        description="Compare saved observation studies",
        inputs=data,
        steps={
            "compare": Step(
                package=COMPARE.id, version=COMPARE.version, inputs={k: "inputs." + k for k in data}
            )
        },
    )
    changes = engineering_changes(a, b)
    # Compare individual pairs as well as the union. Overlapping passes can hide missed events.
    resolution = []
    if changes and all(c["field"].endswith(".parameters.search_step_s") for c in changes):

        def rows(report: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
            return {
                (p["sensor"], p["target"]): report["result"]["steps"][key]
                for key, p in report["pairs"].items()
            }

        old, new = rows(a), rows(b)
        for sensor, target in sorted(old.keys() & new.keys()):
            left, right = old[sensor, target], new[sensor, target]
            first, last = left["output"]["windows"], right["output"]["windows"]
            resolution.append(
                {
                    "sensor": sensor,
                    "target": target,
                    "baseline_step_s": left["parameters"]["search_step_s"],
                    "candidate_step_s": right["parameters"]["search_step_s"],
                    "baseline_windows": len(first),
                    "candidate_windows": len(last),
                    "windows_changed": first != last,
                }
            )
    # The complement of (baseline gaps union candidate coverage) within the shared interval.
    inputs = ComparisonInputs.model_validate(data)
    lost = {}
    for name, base in inputs.baseline.targets.items():
        candidate = inputs.candidate.targets.get(name)
        if base and candidate:
            lost[name] = [
                w.model_dump()
                for w in ranges(inputs.interval, [*base.gaps, *candidate.covered]).gaps
            ]
    hashes_a, hashes_b = a["result"]["input_sha256"], b["result"]["input_sha256"]
    return {
        "interval": data["interval"],
        "result": run(mission, studio_registry()),
        "changed_inputs": sorted(
            k for k in hashes_a.keys() | hashes_b.keys() if hashes_a.get(k) != hashes_b.get(k)
        ),
        "warnings": [
            f"{label}: {message}"
            for label, report in (("Baseline", a), ("Candidate", b))
            for message in report.get("warnings", [])
        ],
        "engineering_changes": changes,
        "lost_intervals": lost,
        "resolution_comparison": resolution,
        "changed_settings": any(c["field"].startswith("pairs.") for c in changes)
        or a["scenario"]["analyses"][a["analysis_id"]]
        != b["scenario"]["analyses"][b["analysis_id"]],
        "environment_changed": a["result"]["environment"] != b["result"]["environment"],
    }


def artifact(report: dict[str, Any], kind: str) -> tuple[str, bytes]:
    if kind == "csv":
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(
            [
                "sensor_id",
                "target_id",
                "entry_utc",
                "exit_utc",
                "duration_s [s]",
                "clipped_start",
                "clipped_end",
                "export_version",
                "verification_status",
                "grid_level",
                "mission_sha256",
                "evidence_scope",
            ]
        )
        for key, pair in report["pairs"].items():
            for w in report["result"]["steps"][key]["output"]["windows"]:
                writer.writerow(
                    [
                        pair["sensor"],
                        pair["target"],
                        w["start"],
                        w["end"],
                        w["duration_s"],
                        w["clipped_start"],
                        w["clipped_end"],
                        "2",
                        "provisional",
                        "nominal",
                        report["result"]["mission_sha256"],
                        "Detected windows only",
                    ]
                )
        return "text/csv; charset=utf-8", stream.getvalue().encode()
    if kind == "html":
        s = report["scenario"]
        name = html.escape(s["analyses"][report["analysis_id"]]["name"])
        interval = s["analyses"][report["analysis_id"]]["interval"] or s["interval"]
        rows = []
        for key, c in report["coverage"]["steps"]["coverage"]["output"]["targets"].items():
            target = html.escape((s["facilities"] | s["satellites"])[key]["name"])
            cells = (
                f"<td>{c['covered_seconds']:.3f}</td><td>{c['percent']:.3f}</td><td>{c['longest_gap_seconds']:.3f}</td>"
                if c
                else '<td colspan="3">No evaluated pair</td>'
            )
            rows.append("<tr><th>" + target + "</th>" + cells + "</tr>")
        out = (
            "<!doctype html><html lang=en><meta charset=utf-8><title>"
            + name
            + "</title><h1>"
            + name
            + "</h1><p>Export v2 · Provisional · nominal grid</p>"
            + "".join(
                "<p><strong>" + html.escape(w) + "</strong></p>" for w in report.get("warnings", [])
            )
            + "<p>"
            + html.escape(s["name"])
            + " · UTC "
            + html.escape(interval["start"])
            + " to "
            + html.escape(interval["end"])
            + "</p><table><thead><tr><th>Target</th><th>Covered seconds</th><th>Coverage %</th><th>Longest gap (s)</th></tr></thead><tbody>"
            + "".join(rows)
            + "</tbody></table><p>Geometric opportunities. Short windows and gaps can be missed between search times.</p><p>Mission SHA-256 <code>"
            + html.escape(report["result"]["mission_sha256"])
            + "</code></p></html>"
        )
        return "text/html; charset=utf-8", out.encode()
    if kind == "zip":
        from . import Scenario, scenario_yaml

        data = io.BytesIO()
        with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(
                "scenario.yaml",
                scenario_yaml(Scenario.model_validate(report["scenario"])),
            )
            archive.writestr("run.json", json.dumps(report, ensure_ascii=False, allow_nan=False))
            for ext in ("csv", "html"):
                archive.writestr("observations." + ext, artifact(report, ext)[1])
        return "application/zip", data.getvalue()
    raise ValueError("Unknown export format")
