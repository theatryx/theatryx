import json
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from importlib.resources import files

import pytest
from pydantic import ValidationError

from theatryx import MissionError
from theatryx.cli import main
from theatryx.studio import Scenario, read_scenario, run_analysis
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
