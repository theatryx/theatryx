"""Published model 4 controls and independent trade study acceptance cases."""

import io
import json
import zipfile
from pathlib import Path

import pytest

from theatryx.studio import (
    TradeResult,
    TradeStudy,
    compare_trade,
    export_trade,
    preview_trade,
    query_trade,
    replay_trade,
    run_trade,
    trade_example,
    verify_trade,
)
from theatryx.studio.extensions import ModelRegistry


@pytest.fixture()
def registry(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "examples/processing/src"))
    from example_processing import model

    models = ModelRegistry()
    models.register(model, "theatryx-example-processing", "0.1.0", "a" * 64)
    return models


def test_grid_limits_and_seed(registry):
    st = trade_example("robustness", registry)
    view = preview_trade(st, models=registry)
    wire = st.model_dump()
    wire["base"]["models"][0]["parameters"]["processing_s"] = 300
    assert preview_trade(TradeStudy.model_validate(wire), models=registry)["trials"] == 75
    assert view["designs"] == 3 and view["trials"] == 75
    assert view == preview_trade(st, models=registry)
    with pytest.raises(ValueError, match="enable-model"):
        preview_trade(st)
    raw = st.model_dump()
    raw["uncertainty"][0]["source"] = " "
    with pytest.raises(ValueError):
        TradeStudy.model_validate(raw)
    raw = st.model_dump()
    raw["axes"].append(raw["axes"][0])
    with pytest.raises(ValueError):
        TradeStudy.model_validate(raw)
    raw = st.model_dump()
    raw["count"] = 101
    with pytest.raises(ValueError):
        TradeStudy.model_validate(raw)
    assert preview_trade(trade_example("regional"))["designs"] == 4


def test_threshold_and_convergence(registry):
    st = trade_example("image", registry)
    assert preview_trade(st, models=registry)["trials"] == 16
    raw = st.model_dump()
    raw["base"]["designs"] = {"Baseline": next(iter(raw["base"]["designs"].values()))}
    raw["axes"][0]["values"] = [100]
    st = TradeStudy.model_validate(raw)
    result = run_trade(st, models=registry)
    assert [d["classification"] for d in result.designs] == [
        "Infeasible",
        "Pareto optimal",
        "Pareto optimal",
        "Dominated",
    ]
    assert result.trials[1]["checks"][-1]["margin"] == pytest.approx(45.0114)
    assert result.trials[0]["checks"][-1]["actual"] is None
    assert result.selection is None
    new = compare_trade(result, limits={"Ready by deadline": 60})
    assert [d["classification"] for d in new.designs] == [
        "Infeasible",
        "Infeasible",
        "Pareto optimal",
        "Dominated",
    ]
    assert new.study != result.study
    assert len(query_trade(result, "sensitivity")) > 0
    with zipfile.ZipFile(io.BytesIO(export_trade(result, "zip"))) as z:
        assert TradeResult.model_validate_json(z.read("trade.json")) == result
    raw = st.model_dump()
    raw["base"]["models"][0]["parameters"]["processing_s"] = 345
    raw["axes"][1]["values"] = [40, 43]
    unstable = verify_trade(
        run_trade(TradeStudy.model_validate(raw), models=registry), models=registry
    )
    assert unstable.verification["status"] == "inconclusive"
    csv = export_trade(unstable, "csv", "trials").decode()
    assert "inconclusive" in csv and "PASS to FAIL" in csv and "Ready by deadline" in csv
    assert len(unstable.verification["rows"]) == 6
    assert any("changed" in x for x in unstable.verification["issues"])


def test_network_replay_exports_and_cancel():
    st = trade_example("network")
    with pytest.raises(ValueError, match="cancel"):
        run_trade(st, cancel=lambda: True)
    result = run_trade(st)
    assert len(result.designs) >= 4
    replay = replay_trade(result, 0, detail="full")
    assert replay.cases[0].checks == result.trials[0]["checks"]
    assert query_trade(result, "trials")
    assert json.loads(export_trade(result, "json"))["rows"] == result.designs
    assert b"classification" in export_trade(result, "csv")
    raw = result.model_dump()
    raw["trials"][0]["checks"][0]["actual"] = 999
    with pytest.raises(ValueError):
        TradeResult.model_validate(raw)
    selected = compare_trade(
        result, selection={"design": result.designs[-1]["design"], "reason": "Check manually"}
    )
    assert selected.selection["reason"] == "Check manually"
    assert result.selection is None


def test_ties_missing_values_and_failure_denominator():
    from theatryx.studio.trade_analysis import classify

    st = trade_example("network")

    def trial(name, status, width):
        return dict(
            design=name,
            architecture="n",
            axes={"Stations": 2},
            checks=[
                {"name": "Coverage", "actual": width},
                {"name": "Longest blackout", "actual": 30},
            ],
            objectives=[],
            status=status,
        )

    rows = [
        trial("A", "PASS", 20),
        trial("B", "PASS", 20),
        trial("C", "PASS", 10),
        trial("D", "PASS", None),
    ]
    assert [r["classification"] for r in classify(st, rows)] == [
        "Pareto optimal",
        "Pareto optimal",
        "Dominated",
        "Undetermined",
    ]
    sample = rows[:1] + [trial("A", "UNDETERMINED", None)]
    d = classify(st, sample)[0]
    assert d["compliance_pct"] == 50 and d["unknown"] == 1 and d["classification"] == "Undetermined"


def test_paired_draws_and_reassessment(registry):
    from theatryx.studio.trades import _grid

    spec = trade_example("robustness", registry)
    draws = [r["inputs"]["model.processing.processing_s"] for r in _grid(spec)]
    assert draws[:25] == draws[25:50] == draws[50:]
    assert [sum(t <= threshold for t in draws[:25]) for threshold in (345.0114, 361.900231)] == [
        15,
        21,
    ]
    raw = spec.model_dump()
    raw["axes"][0]["unit"] = "Wh"
    with pytest.raises(ValueError, match="unit"):
        preview_trade(TradeStudy.model_validate(raw), models=registry)
    raw = spec.model_dump()
    raw["uncertainty"][0].update(mean=340, sigma=12)
    assert len(list(_grid(TradeStudy.model_validate(raw)))) == 75
    raw["uncertainty"][0].update(mean=None, sigma=None, low=None, high=None, choices=[300, 480])
    raw.update(count=3)
    result = run_trade(TradeStudy.model_validate(raw), models=registry)
    assert len(query_trade(result, "models")) == 9
    assert len(query_trade(result, "uncertainty")) == 6
    assert all(t["passed"] == 2 for t in result.designs)
    assert all(t["classification"] == "Infeasible" for t in result.designs)
    assert compare_trade(result, compliance_pct=60).designs[0]["classification"] == "Pareto optimal"
    with pytest.raises(ValueError, match="enable-model"):
        replay_trade(result, 0)
    with pytest.raises(ValueError, match="identity"):
        registry.identities["processing"] = registry.identities["processing"].model_copy(
            update={"sha256": "b" * 64}
        )
        replay_trade(result, 0, models=registry)


def test_grid_oversize_or_duplicate():
    st = trade_example("network").model_dump()
    st["axes"][1]["values"] = list(range(51))
    with pytest.raises(ValueError, match="100 designs"):
        TradeStudy.model_validate(st)
    st["axes"][1]["values"] = [10, 10]
    with pytest.raises(ValueError, match="distinct"):
        TradeStudy.model_validate(st)
    st["axes"][1]["values"] = [10]
    st["axes"][1]["paths"] = ["analyses.opportunities.settings.search_step_s"]
    st["axes"][1]["unit"] = "s"
    with pytest.raises(ValueError, match="variable"):
        preview_trade(TradeStudy.model_validate(st))


def test_api_import_and_export(tmp_path):
    from theatryx.studio.server import Library
    from theatryx.studio.study_api import handle

    lib = Library(tmp_path)
    spec = trade_example("network").model_dump()
    spec["axes"][1]["values"] = [5]
    with pytest.raises(ValueError, match="Preview"):
        handle(lib, "trade/run", {"study": spec})
    out = run_trade(TradeStudy.model_validate(spec))
    saved = handle(lib, "trade/import", {"snapshot": out.model_dump_json()})
    assert handle(lib, "trade/open", {"id": saved["id"]})["designs"] == out.designs
    for fmt in ["svg", "csv", "json", "zip", "html"]:
        assert export_trade(out, fmt)
    with pytest.raises(ValueError, match="valid trial"):
        replay_trade(out, -1)
