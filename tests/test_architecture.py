import io
import zipfile

import pytest

from theatryx.studio import (
    Study,
    example_study,
    examples,
    export_study,
    export_trade,
    run_study,
    run_trade,
    trade_example,
)
from theatryx.studio.server import Library
from theatryx.studio.study_api import handle
from theatryx.studio.trades import digest, trial_study


def test_trial_inspection(tmp_path, monkeypatch):
    result = run_trade(trade_example("network"))
    lib = Library(tmp_path)
    saved = handle(lib, "trade/import", {"snapshot": result.model_dump_json()})
    identity = {"id": saved["id"]}

    def unexpected(*args, **kwargs):
        pytest.fail("inspection executed the model")

    monkeypatch.setattr("theatryx.studio.trades.run_study", unexpected)
    for i, row in enumerate(result.trials):
        data = handle(lib, "trade/architecture", dict(identity, index=i))
        spec = Study.model_validate(data["study"])
        assert digest(spec.model_dump()) == row["input_sha256"] == data["input_sha256"]
        assert data["inputs"] == row["inputs"]
        assert list(spec.designs) == [row["architecture"]]
    for index in (-1, True, "0", len(result.trials)):
        with pytest.raises(ValueError, match="valid trial"):
            handle(lib, "trade/architecture", dict(identity, index=index))
    assert handle(lib, "trade/open", identity)["fingerprint"] == result.fingerprint
    html = export_trade(result, "html").decode()
    assert "Architecture" in html and "Stations" in html
    changed = result.model_copy(deep=True)
    changed.trials[0]["input_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="Changed trial inputs"):
        trial_study(changed, 0)


def test_architecture_reports():
    from theatryx.studio.exports import architecture_rows

    assert len(examples()) == 22
    for entry in examples():
        spec = example_study(entry["id"])
        original = spec.model_dump_json()
        text = str(architecture_rows(spec))
        for name, scenario in spec.designs.items():
            assert name in text
            for key in (*scenario.facilities, *scenario.satellites, *scenario.sensors):
                assert key in text
        assert spec.model_dump_json() == original
        if entry["id"] == "optical":
            assert "focal_mm" in text and "width_px" in text
    result = run_study(example_study("network"), detail="summary")
    with zipfile.ZipFile(io.BytesIO(export_study(result, "zip"))) as z:
        report = z.read("selection.html").decode()
        assert "Architecture" in report and "east_tracker" in report
        assert "Changed" in report and "Alternative" in report
        assert "Minimum elevation (deg)" in report and "half_angle_deg" in report
