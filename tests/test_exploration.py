import io
import json
import zipfile

import pytest

from theatryx.studio import example_study, run_study
from theatryx.studio.portable import restore
from theatryx.studio.server import Library
from theatryx.studio.study_api import handle


def test_equipment_workbench(tmp_path):
    lib = Library(tmp_path)
    scenario = example_study("network").designs["Baseline"].model_dump()
    args = dict(
        scenario=scenario,
        object="east",
        kind="assembly",
        target="local",
        name="Station",
        source="Synthetic",
        applicability="Lab",
    )
    info = handle(lib, "equipment/validate", args)
    assert "east_tracker" in info["sensors"]
    item = handle(lib, "equipment/publish", args)
    ref = dict(target="local", id=item["id"], revision=1)
    handle(lib, "equipment/archive", dict(ref, archived=True))
    assert handle(lib, "equipment/list", {})["items"][0]["archived"]
    assert handle(lib, "equipment/get", ref)["revision"] == 1
    with pytest.raises(ValueError):
        handle(lib, "equipment/archive", dict(ref, target="team", archived=True))
    handle(lib, "equipment/archive", dict(ref, archived=False))
    assert not handle(lib, "equipment/list", {})["items"][0]["archived"]


def test_evidence_and_experiment(tmp_path):
    lib = Library(tmp_path / "one")
    s = example_study("network")
    result = run_study(s, detail="summary")
    raw = result.model_dump_json().encode()
    key = restore(lib, raw)["id"]
    data = dict(id=key, case=0, check=0)
    evidence = handle(lib, "diagnose", data)
    assert evidence["events"] and evidence["solutions"][0]["sensor"] == "east_tracker"
    proposal = handle(lib, "experiment", dict(data, option=0))
    assert proposal["scenario"]["analyses"][s.analysis]["sensors"] == ["telescope", "east_tracker"]
    assert handle(lib, "snapshot", data)[1] == raw
    with pytest.raises(ValueError):
        handle(lib, "experiment", dict(data, option=-1))
    s.designs["Test"] = type(s.designs["Baseline"]).model_validate(proposal["scenario"])
    updated = run_study(s, detail="summary")
    assert updated.cases[-1].checks[0]["actual"] == pytest.approx(73.624, abs=0.001)
    current = restore(lib, updated.model_dump_json().encode())["id"]
    note = dict(baseline="Baseline", experiment=dict(proposal["experiment"], design="Test"))
    handle(lib, "review", dict(id=current, review=note))
    bundle = handle(lib, "export", dict(id=current, format="zip"))[1]
    with zipfile.ZipFile(io.BytesIO(bundle)) as z:
        assert json.loads(z.read("decision.json"))["review"]["experiment"]["design"] == "Test"
    assert (
        restore(Library(tmp_path / "two"), bundle)["review"]["experiment"]["source"] == "Baseline"
    )


def test_selection_changes(tmp_path):
    lib = Library(tmp_path)
    doc = example_study("network").designs["Baseline"].model_dump()
    args = dict(scenario=doc, ids=["east", "coast"], field="minimum_elevation_deg", value=10)
    saved = handle(lib, "bulk", args)
    assert all(saved["facilities"][i]["minimum_elevation_deg"] == 10 for i in args["ids"])
    for bad in [dict(ids=["east", "telescope"]), dict(value=145), dict(field="name"), dict(ids=[])]:
        with pytest.raises(ValueError):
            handle(lib, "bulk", {**args, **bad})
    assert doc["facilities"]["east"]["minimum_elevation_deg"] == 5


@pytest.mark.parametrize("slug", ["power", "delivery", "image", "network"])
def test_diagnostic_scope(tmp_path, slug):
    lib = Library(tmp_path)
    snap = run_study(example_study(slug), detail="summary")
    raw = snap.model_dump_json().encode()
    key = restore(lib, raw)["id"]
    data = dict(id=key, case=0, check=0)
    report = handle(lib, "diagnose", data)
    assert any(s["editor"] == "verify" for s in report["solutions"])
    assert len(report["events"]) <= 1500
    for option, s in enumerate(report["solutions"]):
        if s["editor"] == "verify":
            with pytest.raises(ValueError):
                handle(lib, "experiment", dict(data, option=option))
        else:
            assert (
                handle(lib, "experiment", dict(data, option=option))["experiment"]["source"]
                == snap.cases[0].name
            )
    assert handle(lib, "snapshot", data)[1] == raw
