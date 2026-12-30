import json
import threading
import urllib.error
import urllib.request
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from importlib.resources import files

import pytest
from pydantic import ValidationError

from theatryx import MissionError
from theatryx.cli import main
from theatryx.studio import Scenario, read_scenario, run_analysis, scenario_yaml
from theatryx.studio.server import Library, create_server


@pytest.fixture
def source():
    return files("theatryx.studio").joinpath("example.scenario.yaml").read_bytes()


def test_roundtrip_and_competing_saves(tmp_path, source):
    scenario = read_scenario(source)
    draft = Scenario.model_validate(
        {**scenario.model_dump(), "facilities": {}, "satellites": {}, "sensors": {}, "analyses": {}}
    )
    library = Library(tmp_path)
    key = library.save(draft, None, None)["id"]
    assert library.open(key)["scenario"] == draft.model_dump()

    def update(_):
        try:
            return library.save(scenario, key, 1)["revision"]
        except MissionError as exc:
            return exc.code

    with ThreadPoolExecutor(2) as pool:
        assert set(pool.map(update, range(2))) == {2, "save_conflict"}
    assert Library(tmp_path).open(key)["scenario"] == scenario.model_dump()
    assert library.save(scenario, None, None)["id"] != key
    assert len(library.listing()) == 2


def test_sdk_cli_and_invalid_references(tmp_path, source, capsys):
    s = read_scenario(source)
    path = tmp_path / "study.scenario.yaml"
    path.write_bytes(source)
    assert main(["scenario", "run", str(path), "--analysis", "opportunities"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result == run_analysis(s, "opportunities")
    assert len(result["pairs"]) == 2
    assert main(["scenario", "run", str(path), "--analysis", "missing"]) == 1
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "unknown_analysis"
    d = s.model_dump()
    d["sensors"]["camera"]["platform"] = "missing"
    with pytest.raises(ValidationError, match="unknown parent"):
        Scenario.model_validate(d)
    with pytest.raises(MissionError, match="Duplicate"):
        read_scenario(source + b"\nname: duplicate\n")


def test_http_contract(tmp_path, source):
    server = create_server(tmp_path)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    try:

        def post(action, data, headers=None):
            req = urllib.request.Request(
                origin + "/api/" + action,
                data=json.dumps(data).encode(),
                headers={
                    "Content-Type": "application/json",
                    "X-Theatryx": "studio",
                    **(headers or {}),
                },
            )
            with urllib.request.urlopen(req) as response:
                return json.load(response)

        s = post("import", {"text": source.decode()})
        assert post("validate", {"scenario": s}) == {"status": "valid"}
        plan = post("preflight", {"scenario": s, "analysis": "opportunities"})
        assert plan["pairs"] == [["camera", "coast"], ["telescope", "surveyor"]]
        assert plan["excluded"] == 2
        assert plan["estimated"] == 1448
        assert plan["limit"] == 250_000
        assert plan["retained_samples"] == 362
        compact = post(
            "preflight", {"scenario": s, "analysis": "opportunities", "detail": "summary"}
        )
        assert compact["limit"] == 3_000_000 and compact["retained_samples"] == 0
        assert plan["duration_s"] == 10800
        assert plan["interval"] == s["interval"]
        assert Library(tmp_path).runs() == []
        for action in ["preflight", "run"]:
            large = read_scenario(source).model_dump()
            large["analyses"]["opportunities"]["settings"]["sample_step_s"] = 0.1
            with pytest.raises(urllib.error.HTTPError) as blocked:
                post(action, {"scenario": large, "analysis": "opportunities"})
            assert "200,000" in json.load(blocked.value)["error"]
        layout = {"layout": "events", "events": [220, 350, 32.5]}
        assert post("workspace", layout) == {"saved": True}
        assert Library(tmp_path).workspace() == layout
        with urllib.request.urlopen(origin + "/api/workspace") as r:
            assert json.load(r) == layout
        with pytest.raises(urllib.error.HTTPError):
            post("workspace", {"layout": "bogus", "events": [23, 4, 5]})
        assert Library(tmp_path).workspace() == layout
        updated = {**layout, "explorer": False, "properties": True}
        assert post("workspace", updated) == {"saved": True}
        assert Library(tmp_path).workspace() == updated
        saved = post("save", {"scenario": s})
        with urllib.request.urlopen(origin + "/api/document/" + saved["id"]) as r:
            assert json.load(r)["scenario"] == s
        assert read_scenario(post("export", {"scenario": s})["text"].encode()).model_dump() == s
        with pytest.raises(urllib.error.HTTPError) as conflict:
            post("save", {"scenario": s, "id": saved["id"], "revision": 0})
        assert conflict.value.code == 409
        with pytest.raises(urllib.error.HTTPError) as cross_site:
            post("save", {"scenario": s}, {"Origin": "https://example.org"})
        assert cross_site.value.code == 403
        for path in [
            "/",
            "/app.js",
            "/cesium/Cesium.js",
            "/cesium/Assets/Textures/NaturalEarthII/0/0/0.jpg",
        ]:
            with urllib.request.urlopen(origin + path) as resource:
                assert resource.status == 200 and resource.read(8)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.mark.parametrize(("format_version", "model"), [("1", "1"), ("2", "1"), ("2", "2")])
def test_recover_draft_and_replay_named_snapshot(tmp_path, source, capsys, format_version, model):
    data = read_scenario(source).model_dump()
    data.update(scenario_version=format_version, model_version=model)
    data["interval"]["end"] = "2025-01-01T00:10:00Z"
    original = Scenario.model_validate(data)
    library = Library(tmp_path)
    saved = library.save(original, None, None)
    report = run_analysis(original, "opportunities")
    key = library.record(None, report)
    library.name_run(key, "Before editing")
    with pytest.raises(ValueError, match="already named"):
        library.name_run(key, "Rename")

    data["facilities"]["coast"]["minimum_elevation_deg"] = 20
    edited = Scenario.model_validate(data)
    draft = uuid.uuid4().hex
    library.draft(draft, 2, edited)
    library.draft(draft, 1, original)
    reopened = Library(tmp_path)
    recovered = Scenario.model_validate(reopened.open_draft(draft))
    assert recovered == edited
    assert reopened.open(saved["id"])["scenario"] == original.model_dump()
    reopened.save(recovered, saved["id"], saved["revision"])
    with pytest.raises(MissionError) as conflict:
        library.save(original, saved["id"], saved["revision"])
    assert conflict.value.code == "save_conflict"
    assert reopened.open(saved["id"])["scenario"] == recovered.model_dump()
    assert reopened.run(key) == report

    bundle = tmp_path / "snapshot.zip"
    assert (
        main(
            [
                "scenario",
                "export-run",
                key,
                "--format",
                "zip",
                "--output",
                str(bundle),
                "--library",
                str(tmp_path),
            ]
        )
        == 0
    )
    capsys.readouterr()
    with zipfile.ZipFile(bundle) as archive:
        assert set(archive.namelist()) == {
            "scenario.yaml",
            "run.json",
            "observations.csv",
            "observations.html",
        }
        evidence = json.loads(archive.read("run.json"))
        replay = tmp_path / "isolated.yaml"
        replay.write_bytes(archive.read("scenario.yaml"))
    assert evidence == report
    assert read_scenario(replay.read_bytes()) == original
    assert main(["scenario", "run", str(replay), "--analysis", evidence["analysis_id"]]) == 0
    assert json.loads(capsys.readouterr().out) == evidence
    assert {s["version"] for s in evidence["result"]["steps"].values()} == {model}


def test_oversized_analysis_explains_limit_without_saving(tmp_path, source, capsys):
    data = read_scenario(source).model_dump()
    data["analyses"]["opportunities"]["settings"]["sample_step_s"] = 0.1
    study = Scenario.model_validate(data)
    with pytest.raises(MissionError) as error:
        run_analysis(study, "opportunities")
    assert error.value.code == "analysis_size"
    assert "200,000" in str(error.value) and "fewer pairs" in str(error.value)
    path = tmp_path / "large.yaml"
    path.write_text(scenario_yaml(study), encoding="utf-8")
    library = tmp_path / "unused"
    assert (
        main(
            [
                "scenario",
                "run",
                str(path),
                "--analysis",
                "opportunities",
                "--library",
                str(library),
                "--save-as",
                "Too large",
            ]
        )
        == 1
    )
    output = capsys.readouterr()
    assert not output.out and not library.exists()
    assert json.loads(output.err)["error"] == error.value.as_dict()


@pytest.mark.parametrize("replacement", [b"", b'model_version: "99"'])
def test_missing_or_unknown_model_rejected(source, replacement):
    with pytest.raises(MissionError) as error:
        read_scenario(source.replace(b'model_version: "1"', replacement))
    assert error.value.code == "invalid_scenario"
    assert "model_version" in str(error.value)
