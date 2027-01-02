"""Offline exports of immutable study evidence and selected provider rows."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from html import escape
from typing import Any

from .decisions import Study, StudyResult, measurement_warnings
from .portable import VERSION, manifest
from .providers import DataQuery, Row, number, query_data
from .verification import VerificationReport, fingerprint

FORMATS = {
    "csv": "text/csv",
    "html": "text/html",
    "json": "application/json",
    "zip": "application/zip",
    "svg": "image/svg+xml",
    "png": "image/png",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
    "parquet": "application/octet-stream",
}


def safe_cell(v: Any) -> Any:
    if isinstance(v, str) and v.lstrip("\ufeff \r\n\t\v\f").lstrip().startswith(
        ("=", "+", "-", "@")
    ):
        return "'" + v
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return v


def changes(rows: list[Row]) -> dict[str, list[str]]:
    base: dict[tuple[str, str], Row] = {}
    changed: dict[str, list[str]] = {}
    for r in rows:
        key = str(r.get("index", r.get("design")))
        for c in r.get("checks", []):
            if not r["level"]:
                base[key, c["name"]] = c
            elif (old := base.get((key, c["name"]))) and old["status"] != c["status"]:
                changed.setdefault(key, []).append(
                    f"{key} / {c['name']} / L{r['level']} {old['status']} to {c['status']} "
                    f"(margin {old.get('margin')} to {c.get('margin')} {c.get('unit', '')})"
                )
    return changed


def table(d: Row) -> list[list[Any]]:
    cols = list(d["units"])
    prec = d["query"]["precision"]
    context = {
        k: safe_cell(d[k])
        for k in (
            "export_version",
            "verification_status",
            "fingerprint",
            "definition_sha256",
            "illustrative",
            "evidence_scope",
            "resolution",
            "warnings",
        )
    }
    headings = [safe_cell(k + (" [" + u + "]" if u else "")) for k, u in d["units"].items()]
    headers = [*headings, *context, "grid_level", "changed_verdicts"]
    if len(set(headers)) != len(headers):
        raise ValueError("Column conflicts with an evidence heading. Choose another alias.")
    output = [headers]
    for row in d["rows"]:
        key = str(row.get("index", d["case"])) if d["version"] == "3" else d["case"]
        changed = d["changed_verdicts"].get(key, [])
        if not changed and d["changed_verdicts"] and "index" not in row:
            changed = ["See changed trial or design IDs " + ", ".join(d["changed_verdicts"])]
        output.append(
            [
                *[
                    round(row[k], prec)
                    if type(row[k]) is float and prec is not None
                    else safe_cell(row[k])
                    for k in cols
                ],
                *context.values(),
                safe_cell(row.get("level", "nominal")),
                safe_cell(changed),
            ]
        )
    if not d["rows"]:
        output.append(
            [None] * len(cols)
            + [safe_cell(v) for v in context.values()]
            + ["empty", "No matching rows"]
        )
    return output


def chart(data: Row, y: str) -> tuple[str, list[tuple[int, int]], str, str]:
    rows = data["rows"]
    y = y or next((k for k in data["units"] if any(number(r[k]) for r in rows)), "")
    vals = [r[y] for r in rows if number(r.get(y))]
    if not vals:
        raise ValueError("Choose a numeric series with data")
    low, high = min(vals), max(vals)
    scale = high - low or 1
    xy = [
        (80 + int(i * 795 / max(1, len(rows) - 1)), 315 - int((r[y] - low) * 237 / scale))
        for i, r in enumerate(rows)
        if number(r.get(y))
    ]
    title = f"{data['case']} / {data['provider']['name']} / {y} ({data['units'][y]})"
    return title, xy, f"{low:.5g}", f"{low + scale:.5g}"


def graphic(data: Row, fmt: str, y: str) -> bytes:
    title, xy, lo, hi = chart(data, y)
    labels = [
        (15, 10, title),
        (15, 36, data["caption"]),
        (5, 72, hi),
        (5, 307, lo),
        (80, 342, "Row 1"),
        (730, 342, f"Row {len(data['rows'])}"),
    ]
    if fmt == "svg":
        items = "".join(
            f'<text x="{x}" y="{v + 13}">{escape(label)}</text>' for x, v, label in labels
        )
        marks = "".join(
            f'<circle cx="{x}" cy="{v}" r="3"><title>{escape(y)} · point {i + 1}</title></circle>'
            for i, (x, v) in enumerate(xy)
        )
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="900" height="380" viewBox="0 0 900 380"><rect width="900" height="380" fill="white"/><path d="M76 72V320H880" stroke="#234" fill="none"/>{items}<g fill="#08778a">{marks}</g></svg>'
        ).encode()
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (900, 380), "white")
    draw = ImageDraw.Draw(im)
    draw.line([(76, 72), (76, 320), (880, 320)], fill="#234")
    for x, v, label in labels:
        draw.text((x, v), label, fill="black", font_size=15)
    for x, v in xy:
        draw.ellipse((x - 3, v - 3, x + 3, v + 3), fill="#08778a")
    stream = io.BytesIO()
    im.save(stream, "PNG")
    return stream.getvalue()


def architecture_rows(study: Study) -> list[list[Any]]:
    """Compare input definitions, separately from measured results."""
    names = list(study.designs)
    rows: list[list[Any]] = [["Architecture", "Input", "Reference", "Value"]]
    reference = study.designs[names[0]].model_dump()
    missing = object()

    def changes(path: str, left: Any, right: Any) -> None:
        if left == right:
            return
        if isinstance(left, dict) and isinstance(right, dict):
            for k in sorted(left.keys() | right.keys()):
                changes(path + "." + k, left.get(k, missing), right.get(k, missing))
            return

        def label(x: Any) -> str:
            if x is missing:
                return "Absent"
            if isinstance(x, (list, dict)):
                compact = json.dumps(x, ensure_ascii=False)
                if len(compact) <= 240:
                    return compact
                return f"{len(x)} entries (see definition)"
            return str(x)

        rows.append([name, "Changed " + path, label(left), label(right)])

    for name, scenario in study.designs.items():
        active = scenario.analyses[study.analysis]
        rows.append(
            [name, "Platforms", "", ", ".join([*scenario.satellites, *scenario.facilities])]
        )
        rows.append(
            [
                name,
                "Installed sensors",
                "",
                ", ".join(f"{k} on {v.platform}" for k, v in scenario.sensors.items()),
            ]
        )
        rows.append([name, "Selected sensors", "", ", ".join(active.sensors)])
        rows.append([name, "Targets", "", ", ".join(active.targets)])
        for key, source in scenario.sources.items():
            rows.append([name, key, source.kind, source.name, source.file, source.sha256])
        for site, facility in scenario.facilities.items():
            rows.append([name, site, "Minimum elevation (deg)", facility.minimum_elevation_deg])
        for sensor_id, sensor in scenario.sensors.items():
            rows.append([name, sensor_id, "Mount", sensor.mount.model_dump_json(exclude_none=True)])
        if scenario.engineering:
            for group in ("platforms", "sensors"):
                for key, profile in getattr(scenario.engineering, group).items():
                    settings = profile.model_dump(exclude_none=True)
                    # Long routes and curves remain in the source definition.
                    for field, setting in settings.items():
                        if isinstance(setting, list) and not setting:
                            continue
                        text = json.dumps(setting, ensure_ascii=False)
                        if len(text) > 480:
                            text = "See definition for " + field
                        rows.append([name, key, field, text])
        if name != names[0]:
            rows.append([name, "Configuration differences", names[0], name])
            changes("scenario", reference, scenario.model_dump())
    for model in study.models:
        rows.append(["Shared model", model.identity.id, "", json.dumps(model.parameters)])
    return rows


def export_study(
    result: StudyResult,
    fmt: str,
    q: DataQuery | None = None,
    case: int = 0,
    y: str = "",
    *,
    verification: VerificationReport | None = None,
    review: Row | None = None,
) -> bytes:
    if fmt not in FORMATS:
        raise ValueError("Unknown format")
    if not 0 <= case < len(result.cases):
        raise ValueError("Unknown design")
    c = result.cases[case]
    q = q or DataQuery(provider="coverage")
    from .trades import digest

    if verification and not verification.applies_to(result):
        raise ValueError("Verification belongs to a different snapshot")
    report = verification.model_dump() if verification else c._checks_data.get("report", {})
    data = {
        **query_data(c, q),
        "fingerprint": fingerprint(result),
        "definition_sha256": digest(result.study.model_dump()),
        "model_versions": {k: s.model_version for k, s in result.study.designs.items()},
        "warnings": measurement_warnings(result.study) + c.report.get("warnings", []),
        "verification": report.get("status", "provisional"),
        "verification_scope": report.get("scope", []),
        "issues": report.get("issues", []),
        "changed_verdicts": changes(report.get("convergence", [])),
        "illustrative": True if result.study.example_id else "unspecified",
        "evidence_scope": f"{c.name} / {q.provider}",
        "case": c.name,
        "created": result.created,
        "study": result.study.name,
        "input_sha256": c.report["result"]["input_sha256"],
        "version": result.study.version,
    }
    from .insights import decision, decision_rows

    if fmt == "zip":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("study.json", result.model_dump_json())
            archive.writestr("decision.json", json.dumps(decision(result, review, report)))
            if report:
                archive.writestr("verification.json", json.dumps(report))
            archive.writestr(
                "README.txt",
                "Open this ZIP in Studio with Open evidence. Review study.json for the original definition and inputs. "
                "Check verification.json when present. The manifest checks file integrity. Authorship is unverified. "
                "Replay with the same trusted model versions. Complete raw results are in study.json.",
            )
            for suffix in ("csv", "json", "html"):
                archive.writestr(
                    "selection." + suffix,
                    export_study(
                        result, suffix, q, case, y, verification=verification, review=review
                    ),
                )
            for i, _ in enumerate(result.cases):
                archive.writestr(
                    f"design-{i + 1}/requirements.csv",
                    export_study(
                        result,
                        "csv",
                        DataQuery(provider="requirements"),
                        i,
                        verification=verification,
                    ),
                )
                archive.writestr(
                    f"design-{i + 1}/windows.csv",
                    export_study(
                        result, "csv", DataQuery(provider="windows"), i, verification=verification
                    ),
                )
            manifest(archive, data["fingerprint"], data["verification"])
        return buf.getvalue()
    summary = [
        [
            "Design",
            "Status",
            "Requirement",
            "Actual",
            "Unit",
            "Relation",
            "Limit",
            "Upper",
            "Margin",
            "Decision",
            "Reason",
        ]
    ]
    notes = [
        result.study.name,
        result.study.objective,
        result.created,
        result.conclusion
        if data["verification"] == "verified" and not data["warnings"]
        else "Nominal results only. Recommendation withheld.",
        f"Selection — {c.name} / {q.provider}",
        json.dumps(data["input_sha256"]),
    ]
    for design in result.cases:
        notes.extend(design.report.get("warnings", []))
        for m in design.checks:
            summary.append(
                [
                    design.name,
                    design.status,
                    *[
                        m[k]
                        for k in (
                            "name",
                            "actual",
                            "unit",
                            "op",
                            "limit",
                            "upper",
                            "margin",
                            "status",
                            "reason",
                        )
                    ],
                ]
            )
    if fmt in {"html", "pdf", "xlsx"}:
        summary.extend(decision_rows(decision(result, review, report)))
        summary.extend(architecture_rows(result.study))
    return render_table(data, fmt, q, y, summary, notes)


def render_table(
    data: Row, fmt: str, q: DataQuery, y: str, summary: list[list[Any]], notes: list[str]
) -> bytes:
    """Render a prepared selection without re-executing the underlying study."""
    data["export_version"] = VERSION
    scope = data["verification_scope"]
    data["resolution"] = (
        (scope[0] if scope else "No verification") if isinstance(scope, list) else scope
    ) or "No verification"
    data["verification_status"] = (
        "review required"
        if any("Ambiguous measurement" in w for w in data["warnings"])
        else data["verification"]
    )
    data["caption"] = (
        f"Export v{VERSION} | {data['verification_status']} | "
        f"{'nominal + refinements' if q.provider in ('convergence', 'verification') else 'nominal'} | "
        f"illustrative: {data['illustrative']} | {data['fingerprint'][:16]} | "
        f"{len(data['changed_verdicts'])} with verdict changes"
    )
    notes = [
        data["caption"],
        *data["warnings"],
        *notes,
        data["fingerprint"],
        data["definition_sha256"],
        json.dumps(data["verification_scope"]),
        *data["issues"],
        *[item for group in data["changed_verdicts"].values() for item in group],
    ]
    if fmt == "json":
        return json.dumps(data, allow_nan=False, ensure_ascii=False).encode()
    if fmt == "csv":
        csvfile = io.StringIO(newline="")
        csv.writer(csvfile, delimiter=q.delimiter).writerows(table(data))
        return csvfile.getvalue().encode()
    if fmt == "html":

        def markup(rows: list[list[Any]]) -> str:
            return (
                "<table>"
                + "".join(
                    "<tr>"
                    + "".join(
                        "<td>" + escape(str(v if v is not None else "")) + "</td>" for v in row
                    )
                    + "</tr>"
                    for row in rows
                )
                + "</table>"
            )

        try:
            svg = graphic(data, "svg", y).decode()
        except ValueError:
            svg = ""
        return (
            "<!doctype html><meta charset=utf-8><title>Mission results</title><style>body{font:16px system-ui;margin:3%;color:#123}td{padding:7px;border-bottom:1px solid #bed}tr:first-child{background:#def}svg{max-width:100%}circle:hover{fill:#a30;r:7px}</style><h1>Mission results</h1>"
            + "".join("<p>" + escape(n) + "</p>" for n in notes)
            + markup(summary)
            + svg
            + "<details><summary>Query and units</summary><pre>"
            + escape(json.dumps({k: v for k, v in data.items() if k != "rows"}, indent=2))
            + "</pre></details><details open><summary>Selected rows</summary>"
            + markup(table(data))
            + "</details>"
        ).encode()
    out = io.BytesIO()
    try:
        if fmt in ("png", "svg"):
            return graphic(data, fmt, y)
        if fmt == "parquet":
            import pyarrow as pa
            import pyarrow.parquet as pq

            values = pa.table({k: [r[k] for r in data["rows"]] for k in data["units"]})
            pq.write_table(
                values.replace_schema_metadata(
                    {
                        b"theatryx": json.dumps(
                            {k: v for k, v in data.items() if k != "rows"}
                        ).encode()
                    }
                ),
                out,
            )
        if fmt == "xlsx":
            from openpyxl import Workbook

            book = Workbook(write_only=True)
            for title, rows in (
                ("Results", summary),
                ("Selection", table(data)),
                ("Units", [[k, v] for k, v in data["units"].items()]),
                ("Evidence", [[n] for n in notes + [q.model_dump_json()]]),
            ):
                sheet = book.create_sheet(title)
                sheet.freeze_panes = "A2"
                for row in rows:
                    sheet.append([safe_cell(v) for v in row])
            book.save(out)
        if fmt == "pdf":
            from textwrap import wrap

            from reportlab.pdfgen.canvas import Canvas

            pdf = Canvas(out, pagesize=(842, 595))
            line = 554
            for note in [
                *notes,
                *[" | ".join(str(v) if v is not None else "" for v in row) for row in summary],
                q.model_dump_json(),
                json.dumps(data["units"]),
            ]:
                for piece in wrap(note, width=124):
                    if line < 35:
                        pdf.showPage()
                        line = 554
                    pdf.setFont("Courier", 10)
                    pdf.drawString(35, line, piece)
                    line -= 16
            try:
                heading, points, low, high = chart(data, y)
                pdf.showPage()
                pdf.drawString(45, 540, data["caption"])
                pdf.drawString(45, 520, heading)
                pdf.drawString(45, 490, "Rows in query order, range " + low + " to " + high)
                for x, v in points:
                    pdf.circle(x * 0.9, 490 - v, 1, fill=1)
            except ValueError:
                pass
            pdf.save()
        return out.getvalue()
    except ImportError as exc:
        raise ValueError(f"Install the reports extra for {fmt} export") from exc
