"""Saved evidence must not become an automatic endorsement of another run."""

import pytest

from theatryx.studio import example_study, fidelity_study, run_study, verify_study
from theatryx.studio.server import Library
from theatryx.studio.study_api import handle


def test_persistent_checks(tmp_path):
    lib = Library(tmp_path)
    run = handle(lib, "run", {"study": example_study("short").model_dump()})
    key = {"id": run["id"]}
    checked = handle(lib, "verify", key)
    assert not checked["ranking"]
    report = checked["verification"]
    assert report["status"] == "inconclusive"
    assert handle(lib, "open", key)["verification"] == report
    assert handle(lib, "query", {**key, "query": {"provider": "verification"}})["rows"]
    second = handle(lib, "run", {"study": example_study("first").model_dump()})
    with pytest.raises(ValueError, match="different snapshot"):
        handle(lib, "attach", dict(id=second["id"], report=report))


def test_image():
    s = fidelity_study()
    full = run_study(s)
    summary = run_study(s, detail="summary")
    assert full.ranking == summary.ranking == [["Baseline / 100 mm"]]
    assert [c.status for c in summary.cases] == ["FAIL", "PASS", "FAIL", "FAIL"]
    assert verify_study(summary).status == "verified"
    for a, b in zip(full.cases, summary.cases, strict=True):
        assert a.schedule["tasks"] == b.schedule["tasks"]
        for step in a.report["result"]["steps"].values():
            out = step["output"]
            if "rate_segments" in out:
                assert sum(
                    (hi - lo) * rate / 8 for lo, hi, rate in out["rate_segments"]
                ) == pytest.approx(out["capacity_mb"])
    c = summary.cases[1]
    assert c.schedule["delivered_mb"] == 60
    assert c.schedule["resource_model"] == "2"
    assert min(r["solar_fraction"] for r in c.schedule["resources"]["surveyor"]) == 0
    assert max(r["solar_fraction"] for r in c.schedule["resources"]["surveyor"]) == 1
    assert c.schedule["deliveries"]["survey"]["completion_utc"].startswith("2025-01-01T00:04:")


def test_malformed_profiles():
    from theatryx.studio import Study

    raw = fidelity_study().model_dump()
    d = next(iter(raw["designs"].values()))
    d["engineering"]["sensors"]["downlink"]["radio"]["rate_table"] = [[1, 2]]
    with pytest.raises(ValueError, match="margin table"):
        Study.model_validate(raw)
