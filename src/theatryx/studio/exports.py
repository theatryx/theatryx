"""Offline exports of immutable study evidence and selected provider rows."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from html import escape
from typing import Any

from .decisions import StudyResult
from .providers import DataQuery, Row, number, query_data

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
    if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + v
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return v


def table(d: Row) -> list[list[Any]]:
    cols = list(d["units"])
    prec = d["query"]["precision"]
    return [
        [safe_cell(k) for k in cols],
        *[
            [
                round(row[k], prec)
                if type(row[k]) is float and prec is not None
                else safe_cell(row[k])
                for k in cols
            ]
            for row in d["rows"]
        ],
    ]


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
        (15, 16, title),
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


def export_study(
    result: StudyResult, fmt: str, q: DataQuery | None = None, case: int = 0, y: str = ""
) -> bytes:
    if fmt not in FORMATS:
        raise ValueError("Unknown format")
    if not 0 <= case < len(result.cases):
        raise ValueError("Unknown design")
    c = result.cases[case]
    q = q or DataQuery(provider="coverage")
    data = {
        **query_data(c, q),
        "case": c.name,
        "created": result.created,
        "study": result.study.name,
        "input_sha256": c.report["result"]["input_sha256"],
        "version": result.study.version,
    }
    if fmt == "zip":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("study.json", result.model_dump_json())
            if "report" in c._checks_data:
                archive.writestr("verification.json", json.dumps(c._checks_data["report"]))
            for suffix in ("csv", "json", "html"):
                archive.writestr("selection." + suffix, export_study(result, suffix, q, case, y))
            for i, _ in enumerate(result.cases):
                archive.writestr(
                    f"design-{i + 1}/requirements.csv",
                    export_study(result, "csv", DataQuery(provider="requirements"), i),
                )
                archive.writestr(
                    f"design-{i + 1}/windows.csv",
                    export_study(result, "csv", DataQuery(provider="windows"), i),
                )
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
        result.conclusion,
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
    return render_table(data, fmt, q, y, summary, notes)


def render_table(
    data: Row, fmt: str, q: DataQuery, y: str, summary: list[list[Any]], notes: list[str]
) -> bytes:
    """Render a prepared selection without re-executing the underlying study."""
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
