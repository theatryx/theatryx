"""Decision and handoff regressions shared by Studio and the installed interfaces."""

import io
import zipfile

import pytest

from theatryx.studio import (
    Study,
    TradeStudy,
    example_study,
    export_study,
    export_trade,
    preview_trade,
    replay_trade,
    run_study,
    run_trade,
    trade_example,
    verify_study,
    verify_trade,
)
from theatryx.studio.decisions import Requirement, measure
from theatryx.studio.server import Library
from theatryx.studio.study_api import handle


def test_measurement_collision():
    raw = trade_example("network").model_dump()
    raw["base"]["objectives"][0]["name"] = "Coverage"
    raw["goals"] = {"Coverage": "min"}
    s = TradeStudy.model_validate(raw)
    with pytest.raises(ValueError, match="Ambiguous"):
        preview_trade(s)


@pytest.mark.parametrize("op,limit", [(">=", 2.0), ("<=", 0.0)])
def test_missed_event(op, limit):
    doc = example_study("short").model_dump()
    case = doc["designs"]["Alternative"]
    doc["designs"] = {"Test": case}
    case.update(model_version="4", scenario_version="4", engineering={})
    case["facilities"]["coast"]["minimum_elevation_deg"] = 59.79
    doc["requirements"][0].update(limit=limit, op=op)
    case["analyses"]["opportunities"]["settings"].update(
        sample_step_s=60.0, search_step_s=20.0, tolerance_s=0.1
    )
    s = Study.model_validate(doc)
    r = run_study(s, detail="summary")
    assert verify_study(r).status == "inconclusive"
    report = verify_study(r, minimum_event_s=2)
    assert report.status == "inconclusive" and not report.recommendation
    assert any("probe" in x.lower() for x in report.scope)
    t = run_trade(TradeStudy(base=s, goals={"Usable time": "max"}))
    assert verify_trade(t, minimum_event_s=2).verification["status"] == "inconclusive"
    with pytest.raises(ValueError):
        verify_study(r, minimum_event_s=0)


def test_scope_and_portability(tmp_path):
    t = run_trade(trade_example("network"))
    r = replay_trade(t, 0)
    for stat in ("count", "min", "sum", "max", "mean"):
        req = Requirement.model_validate(
            dict(
                name="Window",
                query=dict(
                    provider="windows",
                    where={"sensor": ["telescope", "east_tracker"]},
                    field="duration_s",
                    statistic=stat,
                ),
                field="duration_s",
                op=">=",
                limit=1,
            )
        )
        c = measure(r.cases[0], req)
        assert c["status"] == "UNDETERMINED" and "east_tracker" in c["reason"]
    for data in (export_trade(t, "zip"), export_study(r, "zip")):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            assert "manifest.json" in archive.namelist()
        from theatryx.studio.portable import restore

        restored = restore(Library(tmp_path), data)
        assert restored["id"]
    csv = export_trade(t, "csv", "trials").decode()
    assert "verification_status" in csv and "provisional" in csv
    assert "export_version" in csv


def test_work_recovery(tmp_path):
    lib = Library(tmp_path)
    item = dict(kind="trade", id="review", seq=2, name="Test", data={"draft": "1, 3,"})
    handle(lib, "draft/save", item)
    handle(lib, "draft/save", dict(item, seq=1, data={}))
    assert handle(Library(tmp_path), "draft/open", {"id": "review"})["data"] == item["data"]
    handle(lib, "draft/save", dict(item, seq=3, data=None))
    assert not handle(lib, "draft/list", {})["items"]


def test_checked_package(tmp_path):
    import json

    from theatryx.studio.portable import restore

    st = example_study("network")
    result = run_study(st, detail="summary")
    report = verify_study(result, minimum_event_s=40)
    assert report.status == "verified"
    raw = export_study(result, "zip", verification=report)
    library = Library(tmp_path)
    saved = restore(library, raw)
    assert saved["verification"]["status"] == "verified"
    assert saved["origin"] == "imported"
    with pytest.raises(ValueError, match="snapshot"):
        export_study(run_study(example_study("short")), "csv", verification=report)
    assert json.loads(export_study(result, "json"))["verification_status"] == "provisional"
    for name in ("study.json", "../study.json"):
        malicious = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(raw)) as z, zipfile.ZipFile(malicious, "w") as out:
            for file in z.namelist():
                out.writestr(name if file == "study.json" else file, z.read(file) + b" ")
        with pytest.raises(ValueError):
            restore(library, malicious.getvalue())
    assert len(handle(library, "list", {})["items"]) == 1


@pytest.mark.parametrize("offset", [0, 1, 2])
def test_fine_control_and_zero_windows(offset):
    from datetime import datetime, timedelta

    doc = example_study("short").model_dump()
    case = doc["designs"]["Alternative"]
    doc["designs"] = {"Control": case}
    case.update(model_version="4", scenario_version="4", engineering={})
    case["interval"]["start"] = (
        (datetime.fromisoformat(case["interval"]["start"]) + timedelta(seconds=offset / 4))
        .isoformat()
        .replace("+00:00", "Z")
    )
    case["facilities"]["coast"]["minimum_elevation_deg"] = 59.79
    doc["requirements"][0].update(limit=2, op=">=")
    settings = case["analyses"]["opportunities"]["settings"]
    settings.update(sample_step_s=3.0, search_step_s=1.0, tolerance_s=0.01)
    result = run_study(Study.model_validate(doc), detail="summary")
    assert result.cases[0].checks[0]["actual"] == pytest.approx(3.02, abs=0.04)
    assert verify_study(result, minimum_event_s=2).status == "verified"
    case["facilities"]["coast"]["minimum_elevation_deg"] = 85.0
    empty = run_study(Study.model_validate(doc), detail="summary")
    pair = next(iter(empty.cases[0].report["pairs"].values()))
    req = Requirement.model_validate(
        dict(
            name="Zero",
            field="duration_s",
            query=dict(
                provider="windows",
                where={"sensor": [pair["sensor"]]},
                statistic="count",
                field="duration_s",
            ),
            op="=",
            limit=0,
        )
    )
    check = measure(empty.cases[0], req)
    assert check["actual"] == 0 and check["scope"]["evaluated"]["sensor"] == [pair["sensor"]]
    assert verify_study(empty).status == "inconclusive"
    assert verify_study(empty, minimum_event_s=2).status == "verified"
    skipped = verify_study(empty, minimum_event_s=1e-8)
    assert skipped.status == "inconclusive" and any(
        "probe skipped" in item for item in skipped.scope
    )


def test_rename_preserves_front_and_history(tmp_path):
    from theatryx.studio import compare_trade
    from theatryx.studio.trade_analysis import classify
    from theatryx.studio.trades import snapshot

    doc = trade_example("network").model_dump()
    doc["axes"][1]["values"] = [5]
    for req in doc["base"]["requirements"]:
        req["limit"] = 100 if req["op"] == "<=" else 0

    def named(name):
        doc["base"]["objectives"][0]["name"] = name
        doc["goals"] = {name: "min"}
        return TradeStudy.model_validate(doc)

    a, b = run_trade(named("Longest blackout")), run_trade(named("Outage"))
    assert (
        [x["classification"] for x in a.designs]
        == [x["classification"] for x in b.designs]
        == ["Dominated", "Pareto optimal"]
    )
    assert [x["Longest blackout"] for x in a.designs] == [x["Outage"] for x in b.designs]
    ambiguous = named("Coverage")
    rows = b.trials
    for row in rows:
        row["objectives"][0]["name"] = "Coverage"
    old = snapshot(
        study=ambiguous, trials=rows, created=b.created, designs=classify(ambiguous, rows)
    )
    imported = handle(Library(tmp_path), "trade/import", {"snapshot": old.model_dump_json()})
    assert "Ambiguous" in imported["warnings"][0]
    with pytest.raises(ValueError, match="Ambiguous"):
        compare_trade(old)
