"""Regression cases for study decisions and offline equipment reuse."""

import io
import json
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pytest

from theatryx.studio import example_study, run_study, run_trade, trade_example
from theatryx.studio.portable import restore
from theatryx.studio.server import Library
from theatryx.studio.study_api import handle, summary


def test_network_decision(tmp_path):
    from theatryx.studio.insights import diagnostics, impact

    result = run_study(example_study("network"), detail="summary")
    before, after = result.cases
    i = next(i for i, c in enumerate(before.checks) if c["field"] == "longest_gap_seconds")
    finding = diagnostics(result, before)[i]
    assert "UTC" in finding["evidence"] and "east_tracker" in finding["experiment"]
    assert "Previous contact" in finding["evidence"] and "Next contact" in finding["evidence"]
    assert any("passes" in r["name"] for r in impact(result, before, after))
    assert finding["focus"] == "opportunities"
    delta = impact(result, before, after)
    assert delta[i]["change"] == pytest.approx(-17.371, abs=0.002)
    assert delta[i]["effect"] == "Improved"
    assert impact(result, after, before)[i]["effect"] == "Worse"
    after.checks.reverse()
    assert impact(result, before, after)[i]["change"] == pytest.approx(-17.371, abs=0.002)
    after.checks.reverse()
    lib = Library(tmp_path)
    raw = result.model_dump_json().encode()
    saved = restore(lib, raw)
    state = {"baseline": before.name, "candidate": after.name, "reason": "Meets 80 minutes"}
    handle(lib, "review", {"id": saved["id"], "review": state})
    assert handle(lib, "snapshot", {"id": saved["id"]})[1] == raw
    with pytest.raises(ValueError):
        handle(lib, "review", dict(id=saved["id"], review=dict(state, baseline="unknown")))
    for fmt in ["html", "zip"]:
        out = handle(lib, "export", dict(id=saved["id"], case=1, format=fmt))[1]
        if fmt == "zip":
            with zipfile.ZipFile(io.BytesIO(out)) as z:
                assert json.loads(z.read("decision.json"))["review"]["baseline"] == before.name
            assert restore(Library(tmp_path / "new"), out)["review"]["reason"] == state["reason"]
        else:
            assert b"Meets 80 minutes" in out and b"UTC" in out and b"Decision summary" in out
    after.checks[i]["unit"] = "m"
    assert impact(result, before, after)[i]["change"] is None
    before.checks[i].update(actual=None, status="UNDETERMINED", reason="Missing sensor")
    assert "Missing sensor" in diagnostics(result, before)[i]["evidence"]
    assert summary(result, "sample")["cases"][0]["checks"][i]["actual"] is None


def test_trade_reference(tmp_path):
    lib = Library(tmp_path)
    result = run_trade(trade_example("network"))
    saved = restore(lib, result.model_dump_json().encode())
    state = {"baseline": result.trials[1]["design"], "trial": 1}
    handle(lib, "trade/review", dict(id=saved["id"], review=state))
    with pytest.raises(ValueError):
        handle(lib, "trade/review", dict(id=saved["id"], review=dict(state, trial=0)))
    out = handle(lib, "trade/export", dict(provider="designs", format="zip", id=saved["id"]))[1]
    restored = restore(Library(tmp_path / "restore"), out)
    from theatryx.studio.insights import decision

    report = decision(result, state)
    assert report["comparisons"] and report["comparisons"][0]["baseline"] == state["baseline"]
    assert "margin" in report["findings"][0]["evidence"]
    assert restored["review"]["trial"] == 1
    assert restored["fingerprint"] == result.fingerprint


def test_catalog(tmp_path):
    team = tmp_path / "team"
    team.mkdir()
    a = Library(tmp_path / "one", team_library=team)
    b = Library(tmp_path / "two", team_library=team)
    original = example_study("network").designs["Baseline"].model_dump()
    args = dict(
        scenario=original,
        object="east",
        kind="assembly",
        name="Remote site",
        source="Synthetic",
        description="East tracker",
        applicability="Ground",
        target="team",
    )
    entry = handle(a, "equipment/publish", args)
    assert entry["revision"] == 1
    assert handle(b, "equipment/list", {})["items"][0]["id"] == entry["id"]
    ref = dict(id=entry["id"], revision=1, target="team")
    inserted = handle(
        b, "equipment/apply", dict(ref, scenario=original, analysis="opportunities", activate=True)
    )
    doc = inserted["scenario"]
    assert len(doc["sensors"]) == len(original["sensors"]) + 1
    assert len(doc["analyses"]["opportunities"]["sensors"]) == 2
    assert inserted["object"] in doc["sources"]
    assert str(team) not in json.dumps(doc)
    assert handle(b, "equipment/apply", dict(ref, scenario=doc))["object"] != inserted["object"]

    def publish(lib):
        try:
            return handle(lib, "equipment/publish", dict(args, change="Review tracker", **ref))[
                "revision"
            ]
        except ValueError:
            return 0

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(publish, [a, b])) == [0, 2]
    with pytest.raises(ValueError):
        handle(a, "equipment/apply", dict(ref, scenario=doc, id="../oops"))
    updated = handle(
        b, "equipment/apply", dict(ref, revision=2, scenario=doc, replace=inserted["object"])
    )
    assert len(updated["scenario"]["sensors"]) == len(doc["sensors"])
    team.rename(tmp_path / "disconnected")
    assert handle(b, "equipment/list", {})["offline"]
    assert handle(b, "equipment/apply", dict(ref, scenario=original))["scenario"]["sources"]
    with pytest.raises(ValueError):
        handle(b, "equipment/publish", args)
    assert handle(a, "equipment/publish", dict(args, target="local"))["revision"] == 1


def test_equipment_profiles_and_handoff(tmp_path, monkeypatch):
    from theatryx.studio.equipment import Folder
    from theatryx.studio.models import Scenario

    lib = Library(tmp_path / "local")
    study = example_study("image")
    name = next(iter(study.designs))
    doc = study.designs[name].model_dump()
    for kind, obj in [("sensor", "camera"), ("capability", "downlink"), ("platform", "surveyor")]:
        args = dict(
            scenario=doc,
            object=obj,
            kind=kind,
            name=obj,
            source="Synthetic",
            applicability="Lab",
            target="local",
        )
        entry = handle(lib, "equipment/publish", args)
        ref = dict(id=entry["id"], target="local", revision=1)
        component = handle(lib, "equipment/get", ref)
        result = handle(
            lib,
            "equipment/apply",
            dict(
                ref,
                scenario=doc,
                parent="surveyor" if kind == "sensor" else obj,
                targets={"camera": doc["sensors"]["camera"]["target"]},
            ),
        )
        if kind == "sensor":
            assert result["object"] != "camera"
            assert (
                result["scenario"]["engineering"]["sensors"][result["object"]]
                == doc["engineering"]["sensors"]["camera"]
            )
            with pytest.raises(ValueError):
                handle(lib, "equipment/apply", dict(ref, scenario=doc, parent="missing"))
            if doc["sensors"]["camera"]["target"]:
                with pytest.raises(ValueError, match="target"):
                    handle(lib, "equipment/apply", dict(ref, scenario=doc, parent="surveyor"))
        elif kind == "capability":
            assert "radio" in entry["capabilities"]
            assert result["object"] == obj
            component["payload"]["instruments"][obj]["active_w"] = -1
            with pytest.raises(ValueError):
                handle(lib, "equipment/publish", dict(args, component=component))
        else:
            assert result["object"] != obj
        doc = result["scenario"]
    study.designs[name] = Scenario.model_validate(doc)
    saved = run_study(study, detail="summary")
    restored = restore(Library(tmp_path / "elsewhere"), saved.model_dump_json().encode())
    assert restored["study"]["designs"][name]["sources"] == doc["sources"]

    def deny(*a):
        raise PermissionError("Read only")

    monkeypatch.setattr(Folder, "publish", deny)
    with pytest.raises(ValueError, match="permissions"):
        handle(lib, "equipment/publish", args)


@pytest.mark.parametrize("slug", ["power", "delivery", "image"])
def test_recorded_evidence(slug):
    from theatryx.studio.insights import diagnostics

    result = run_study(example_study(slug), detail="summary")
    for case in result.cases:
        for check, item in zip(case.checks, diagnostics(result, case), strict=True):
            assert item["experiment"] and item["evidence"]
            if check["provider"] == "resources" and check["actual"] is not None:
                assert "UTC" in item["evidence"]
