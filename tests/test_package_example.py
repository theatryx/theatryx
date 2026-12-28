import runpy
from pathlib import Path

from theatryx.cli import main


def test_documented_extension(tmp_path, monkeypatch):
    doc = (Path(__file__).resolve().parents[1] / "docs" / "PACKAGE_SPEC.md").read_text(
        encoding="utf-8"
    )
    example = doc.split("```python\n", 1)[1].split("\n```", 1)[0]
    monkeypatch.chdir(tmp_path)
    assert main(["init"]) == 0
    script = tmp_path / "sample_requirement.py"
    script.write_text(example, encoding="utf-8")
    result = runpy.run_path(str(script))["result"]
    assert result["execution_order"] == ["elevation", "summary", "requirement"]
