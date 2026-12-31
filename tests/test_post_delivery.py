"""Acceptance of an explicitly selected model, including offline evidence."""

import json
import sys
from pathlib import Path

import pytest

from theatryx.studio import DataQuery, Study, StudyResult, example_study, query_data, run_study
from theatryx.studio.exports import export_study
from theatryx.studio.extensions import ModelRegistry, load_models


@pytest.fixture()
def models(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "examples" / "processing" / "src"))
    from example_processing import model

    registry = ModelRegistry()
    registry.register(model, "theatryx-example-processing", "0.1.0", "a" * 64)
    return registry


def definition(models, delay=300):
    spec = example_study("delivery").model_dump()
    spec.update(
        version="2", models=[models.select("processing", {"processing_s": delay}).model_dump()]
    )
    spec["requirements"].append(
        dict(
            name="Ready by deadline",
            limit=0,
            op=">=",
            field="margin_s",
            query={"provider": "model.processing", "where": {"request": ["survey"]}},
        )
    )
    return Study.model_validate(spec)


@pytest.mark.parametrize("detail", ["full", "summary"])
@pytest.mark.parametrize(
    "delay,margin,status", [(300, 142.935642, "PASS"), (480, -37.064358, "FAIL")]
)
def test_decision(models, detail, delay, margin, status):
    s = definition(models, delay)
    result = run_study(s, models=models, detail=detail)
    assert result.version == "2"
    a, b = result.cases
    assert a.status == status and a.checks[-1]["actual"] == pytest.approx(margin)
    assert b.status == "FAIL" and b.checks[-1]["status"] == "UNDETERMINED"
    assert b.checks[-1]["actual"] is None
    assert result.ranking == ([["Baseline"]] if status == "PASS" else [])
    saved = StudyResult.model_validate_json(result.model_dump_json())
    q = DataQuery(provider="model.processing")
    data = query_data(saved.cases[0], q)
    assert data["rows"][0]["ready"] == (margin >= 0)
    assert data["units"]["margin_s"] == "s"
    assert query_data(saved.cases[1], q)["rows"][0]["ready_utc"] is None
    assert json.loads(export_study(saved, "json", q))["rows"] == data["rows"]
    assert b"margin_s" in export_study(saved, "csv", q)
    with pytest.raises(ValueError, match="enable-model"):
        run_study(saved.study)


def test_pins_and_preflight(models):
    s = definition(models).model_dump()
    s["models"][0]["identity"]["sha256"] = "b" * 64
    with pytest.raises(ValueError, match="identity"):
        run_study(Study.model_validate(s), models=models)
    with pytest.raises(ValueError):
        definition(models, -1)
    with pytest.raises(ValueError):
        Study.model_validate({**s, "version": "1"})
    with pytest.raises(ValueError, match="campaign"):
        Study.model_validate({**s, "sweep": {"seed": 1}})
    with pytest.raises(ValueError):
        load_models(["../../not_installed"])
    with pytest.raises(ValueError):
        load_models(["theatryx"])
    assert "not_installed" not in sys.modules


def test_legacy_and_multiple_requests(models):
    spec = definition(models).model_dump()
    for d in spec["designs"].values():
        req = d["engineering"]["requests"]
        req["second"] = req["survey"].copy()
    r = run_study(Study.model_validate(spec), models=models, detail="summary")
    rows = query_data(r.cases[0], DataQuery(provider="model.processing"))["rows"]
    assert {row["request"] for row in rows} == {"survey", "second"}
    legacy = run_study(example_study("delivery"), models=models)
    assert legacy.version == "1" and [c.status for c in legacy.cases] == ["PASS", "FAIL"]
    assert '"models"' not in legacy.model_dump_json()


@pytest.mark.parametrize(
    ("contacts", "interruption", "mb", "complete"),
    [
        ([], "resume", 0, False),
        ([("00:02:00", "00:02:48")], "resume", 30, False),
        ([("00:02:00", "00:02:48"), ("00:09:12", "00:10:00")], "continuous", 0, False),
        ([("00:02:00", "00:02:48"), ("00:09:12", "00:10:00")], "resume", 60, True),
        ([("00:08:24", "00:10:20")], "continuous", 60, True),
    ],
)
def test_delivery_hand_windows(contacts, interruption, mb, complete):
    """8 Mbit/s x 60 s yields 60 MB. Each 48 s at 5 Mbit/s moves 30 MB."""
    from theatryx.studio import example
    from theatryx.studio.planning import Policy, ScheduleInputs, schedule

    scenario = example("delivery").model_dump()
    engineering = scenario["engineering"]
    engineering["requests"]["survey"]["interruption"] = interruption
    engineering["platforms"]["surveyor"].update(slew_deg_s=None, settle_s=0)

    def span(a, b):
        return dict(start="2025-01-01T" + a + "Z", end="2025-01-01T" + b + "Z")

    data = dict(
        study=scenario,
        opportunities=dict(
            span=span("00:00:00", "00:11:00"),
            contacts=[
                dict(sensor="camera", target="coast", windows=[span("00:00:00", "00:01:00")]),
                dict(
                    sensor="downlink", target="receiver", windows=[span(a, b) for a, b in contacts]
                ),
            ],
        ),
    )
    plan = schedule(ScheduleInputs.model_validate(data), Policy())
    transfer = plan.deliveries["survey"]
    assert transfer["complete"] is complete and transfer["delivered_mb"] == mb
    assert transfer["remaining_mb"] == 60 - mb
    assert transfer["completion_utc"] == ("2025-01-01T00:10:00Z" if complete else None)
    assert plan.resources["surveyor"][-1]["storage_mb"] == pytest.approx(60 - mb)
    engineering["platforms"]["surveyor"]["storage"]["capacity_mb"] = 59
    overflow = schedule(ScheduleInputs.model_validate(data), Policy())
    assert "storage" in overflow.rejected["survey"] and not overflow.deliveries


def test_registry_conflicts_and_failure(models):
    from dataclasses import replace

    from theatryx import MissionError

    model = models.registry.get("processing")
    with pytest.raises(MissionError):
        models.register(model, "other", "1", "a" * 64)
    with pytest.raises(ValueError):
        models.register(replace(model, id="studio.requirements"), "other", "1", "a" * 64)

    def broken(*args):
        raise ValueError("No processor available")

    registry = ModelRegistry()
    registry.register(replace(model, execute=broken), "other", "1", "b" * 64)
    with pytest.raises(MissionError, match="No processor available"):
        run_study(definition(registry), models=registry)


def test_no_execution_on_read(models, monkeypatch):
    from theatryx.studio import extensions

    snap = run_study(definition(models), models=models).model_dump_json()

    def unexpected(*args):
        raise AssertionError("Unexpected model loading")

    monkeypatch.setattr(extensions.metadata, "distribution", unexpected)
    saved = StudyResult.model_validate_json(snap)
    assert export_study(saved, "zip", DataQuery(provider="model.processing"))[:2] == b"PK"
    spec = json.loads(snap)
    spec["cases"][0]["model_results"]["model.processing"]["selection"]["parameters"][
        "processing_s"
    ] = 2
    with pytest.raises(ValueError, match="identity"):
        StudyResult.model_validate(spec)


def test_only_model_plots_include_request_ids(models):
    from theatryx.studio.study_api import plot_data

    saved = run_study(definition(models), models=models, detail="summary")
    chart = plot_data(saved, ["resources:battery_wh", "model.processing:margin_s"])[0]
    assert "request" not in chart["resources:battery_wh"]["rows"][0]
    assert chart["model.processing:margin_s"]["rows"][0]["request"] == "survey"
