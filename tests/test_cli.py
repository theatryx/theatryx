import json

from theatryx import __version__
from theatryx.cli import main


def test_cli_lifecycle(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["init"]) == 0
    capsys.readouterr()
    original = (tmp_path / "mission.yaml").read_bytes()
    assert main(["init"]) == 1
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "io_error"
    assert (tmp_path / "mission.yaml").read_bytes() == original
    assert main(["packages", "list"]) == 0
    assert [p["id"] for p in json.loads(capsys.readouterr().out)] == [
        "geometry.visibility",
        "visibility.summary",
    ]
    assert main(["packages", "describe", "geometry.visibility"]) == 0
    description = json.loads(capsys.readouterr().out)
    assert description["output"]["properties"]["angle_unit"]["const"] == "deg"
    assert main(["validate", "mission.yaml"]) == 0
    assert json.loads(capsys.readouterr().out)["execution_order"] == ["elevation", "summary"]
    assert main(["run", "mission.yaml"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["steps"]["summary"]["version"] == "0.0.1"
    assert result["environment"]["distributions"]["theatryx"] == __version__
    assert main(["packages", "describe", "absent"]) == 1
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "unknown_package"


def test_invalid_file_exits_with_single_stderr_record(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text("schema_version: false", encoding="utf-8")
    assert main(["run", str(bad)]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert json.loads(output.err)["error"]["code"] == "invalid_mission"
