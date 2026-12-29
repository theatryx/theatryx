"""Decision acceptance, independent network targets and exports."""

import io
import json
import zipfile

import pytest

from theatryx.studio import example_study, export_study, query_data, run_study
from theatryx.studio.decisions import Requirement, Study, assess
from theatryx.studio.providers import DataQuery


@pytest.fixture(scope="module")
def network():
    return run_study(example_study("network"))


def test_network(network):
    a, b = network.cases
    assert a.status == "FAIL" and b.status == "PASS"
    assert [c["actual"] for c in b.checks] == pytest.approx([73.6237, 21.0348, 37.8626], abs=0.001)
    assert network.ranking == [["Alternative"]]
    assert b.checks[0]["margin"] == pytest.approx(6.3763, abs=0.001)
    assert len(query_data(b, DataQuery(provider="windows"))["rows"]) == 4
    assert query_data(
        a,
        DataQuery(
            provider="coverage", columns=["covered_seconds"], units={"covered_seconds": "min"}
        ),
    )["rows"][0]["covered_seconds"] == pytest.approx(17.2246, abs=0.001)


def test_boundaries(network):
    req = Requirement(
        name="Coverage", query=DataQuery(provider="coverage"), field="percent", op=">=", limit=20.0
    )
    assert assess(req, 20.0)["status"] == "PASS"
    assert assess(req, None)["status"] == "UNDETERMINED"
    assert assess(req, 19.999)["status"] == "FAIL"
    assert run_study(example_study("short")).cases[0].status == "UNDETERMINED"
    study = example_study("network").model_dump()
    study["requirements"] = []
    assert run_study(Study.model_validate(study)).cases[0].status == "UNASSESSED"
    with pytest.raises(ValueError):
        query_data(network.cases[0], DataQuery(provider="coverage", units={"percent": "s"}))


def test_exports(network):
    q = DataQuery(provider="coverage")
    for fmt, magic in [
        ("csv", b"target"),
        ("json", b"{"),
        ("html", b"<!"),
        ("svg", b"<svg"),
        ("zip", b"PK"),
    ]:
        data = export_study(network, fmt, q)
        assert data.startswith(magic)
    archive = zipfile.ZipFile(io.BytesIO(data))
    assert json.loads(archive.read("study.json"))["cases"][1]["status"] == "PASS"


def test_optional_exports(network):
    q = DataQuery(provider="coverage")
    pytest.importorskip("openpyxl")
    import openpyxl

    assert (
        openpyxl.load_workbook(io.BytesIO(export_study(network, "xlsx", q)))["Selection"][
            "A2"
        ].value
        == "surveyor"
    )
    pytest.importorskip("pyarrow")
    import pyarrow.parquet as pq

    assert pq.read_table(io.BytesIO(export_study(network, "parquet", q)))["passes"].to_pylist() == [
        2
    ]
    pytest.importorskip("PIL")
    assert export_study(network, "png", q).startswith(b"\x89PNG")
    pytest.importorskip("reportlab")
    assert export_study(network, "pdf", q).startswith(b"%PDF")


def test_derived_and_stats(network):
    c = network.cases[1]
    from theatryx.studio.providers import Derived

    d = Derived(name="share", left="percent", op="/", right=100.0)
    assert query_data(c, DataQuery(provider="coverage", derived=[d]))["rows"][0][
        "share"
    ] == pytest.approx(0.210348, abs=0.00001)
    assert query_data(c, DataQuery(provider="windows", statistic="sum", field="duration_s"))[
        "rows"
    ][0]["value"] == pytest.approx(37.86263 * 60, abs=0.01)
    with pytest.raises(ValueError):
        query_data(c, DataQuery(provider="windows", step_s=1))
    rows = query_data(
        c, DataQuery(provider="relative", step_s=20, where={"sensor": ["telescope"]})
    )["rows"]
    assert 0 < rows[0]["range_m"] and len(rows) > 100
    assert any(r["interpolated"] for r in rows)


def test_preview_library():
    import gzip
    from importlib.resources import files

    from theatryx.studio import examples

    previews = json.loads(
        gzip.decompress(files("theatryx.studio").joinpath("previews.json.gz").read_bytes())
    )
    assert len(previews) == len(examples()) == 19
    for key, preview in previews.items():
        st = example_study(key)
        assert st.model_dump(mode="json") == preview["study"]
        assert all(c["checks"] for c in preview["cases"])
        for panel in st.dashboard.panels:
            assert all(panel in p for p in preview["plots"])
    stats = previews["campaign"]["cases"][0]["campaign"]["coverage_s"]
    assert stats["min"] < stats["max"]
    assert previews["delivery"]["cases"][1]["checks"][0]["status"] == "FAIL"


def test_multicase_and_advisory(network):
    data = network.study.model_dump()
    data["designs"]["Twin"] = data["designs"]["Alternative"]
    assert run_study(Study.model_validate(data)).ranking == [["Alternative", "Twin"]]
    for req in data["requirements"]:
        req["mandatory"] = False
    assert not run_study(Study.model_validate(data)).ranking
    with pytest.raises(ValueError, match="cancelled"):
        run_study(network.study, lambda: True)
    data["designs"]["Twin"]["interval"]["end"] = "2025-01-01T04:00:00Z"
    with pytest.raises(ValueError):
        Study.model_validate(data)


def test_time_and_math(network):
    from theatryx.studio.providers import Derived, aggregate

    c = network.cases[0]
    rows = [{"time": "2025-01-01T00:00:00Z", "x": 0.0}, {"time": "2025-01-01T00:00:10Z", "x": 4.0}]
    for stat, expected in [
        ("above_s", 7.5),
        ("below_s", 2.5),
        ("integral", 20.0),
        ("percentile", 2.0),
        ("std", 2.0),
    ]:
        assert aggregate(
            rows, DataQuery(provider="samples", statistic=stat, field="x", threshold=1.0)
        ) == pytest.approx(expected)
    with pytest.raises(ValueError):
        query_data(c, DataQuery(provider="state", start="2026-01-01"))
    with pytest.raises(ValueError):
        query_data(c, DataQuery(provider="samples", step_s=0.00001))
    with pytest.raises(ValueError):
        query_data(c, DataQuery(provider="samples", step_s=10.0, where={"observable": ["True"]}))
    assert (
        query_data(
            c,
            DataQuery(
                provider="coverage",
                derived=[Derived(name="bad", left="percent", op="/", right=0.0)],
            ),
        )["rows"][0]["bad"]
        is None
    )
    assert query_data(c, DataQuery(provider="coverage", units={"percent": "fraction"}))["rows"][0][
        "percent"
    ] == pytest.approx(0.095692, abs=0.00001)


def test_snapshot_api(tmp_path):
    from theatryx.studio.server import Library
    from theatryx.studio.study_api import handle

    lib = Library(tmp_path)
    assert handle(lib, "list", {})["items"] == []
    data = handle(lib, "run", {"study": example_study("network").model_dump()})
    key = data["id"]
    data["study"]["name"] = "updated"
    assert handle(lib, "open", {"id": key})["study"]["name"] != "updated"
    assert (
        len(
            handle(lib, "query", {"id": key, "offset": 100, "query": {"provider": "samples"}})[
                "rows"
            ]
        )
        == 81
    )
    handle(lib, "save", {"item": {"name": "Access", "query": {"provider": "coverage"}}})
    assert handle(Library(tmp_path), "templates", {})["items"][0]["name"] == "Access"


def test_access_differences(network):
    rows = query_data(network.cases[1], DataQuery(provider="changes"))["rows"]
    assert rows[0]["gained_seconds"] == pytest.approx(1238.28, abs=0.01)
    assert rows[0]["lost_seconds"] == pytest.approx(0.0)
    assert network.cases[1].comparison["changed_inputs"]
    assert network.cases[1].comparison["engineering_changes"]


def test_cli_round_trip(tmp_path, capsys, network):
    from theatryx.cli import main
    from theatryx.studio import StudyResult

    path = tmp_path / "run.json"
    assert main(["study", "--example", "network", "--out", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["ranking"] == network.ranking
    snap = StudyResult.model_validate_json(path.read_bytes())
    assert snap.cases[1].checks == network.cases[1].checks
    q = tmp_path / "query.json"
    q.write_text('{"provider":"windows","columns":["sensor","duration_s"]}')
    out = tmp_path / "result.csv"
    args = ["data", str(path), "--case", "1", "--query", str(q), "--out", str(out)]
    assert main(args) == 0
    assert "east_tracker" in out.read_text()
    assert main(args) == 1


def test_missing_object_count_cannot_pass(network):
    from theatryx.studio.decisions import measure

    req = Requirement(
        name="No windows",
        field="value",
        op="=",
        limit=0,
        query=DataQuery(
            provider="windows", statistic="count", field="value", where={"target": ["typo"]}
        ),
    )
    result = measure(network.cases[1], req)
    assert result["status"] == "UNDETERMINED" and result["actual"] is None
    assert "target" in result["reason"]


def test_network_decisions_from_utc_intervals(network):
    """Reconstruct union and complement directly from UTC endpoints.

    Each endpoint is serialized to microseconds. Allow ten microseconds over
    the four windows, independently of the physical event-search tolerance.
    """
    from datetime import datetime
    from itertools import pairwise

    for case in network.cases:
        interval = network.study.designs[case.name].interval
        windows = query_data(case, DataQuery(provider="windows"))["rows"]
        spans = [
            (datetime.fromisoformat(w["start"]), datetime.fromisoformat(w["end"])) for w in windows
        ]
        start = datetime.fromisoformat(str(interval.start))
        end = datetime.fromisoformat(str(interval.end))
        edges = sorted({start, end, *(edge for span in spans for edge in span)})
        observed = longest = gap = 0.0
        for left, right in pairwise(edges):
            seconds = (right - left).total_seconds()
            if any(a <= left and b >= right for a, b in spans):
                observed += seconds
                gap = 0
            else:
                gap += seconds
                longest = max(longest, gap)
        blackout, percent, minutes = [row["actual"] for row in case.checks]
        assert blackout * 60 == pytest.approx(longest, abs=1e-5)
        assert minutes * 60 == pytest.approx(observed, abs=1e-5)
        assert percent * (end - start).total_seconds() / 100 == pytest.approx(observed, abs=1e-5)
