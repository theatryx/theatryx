"""Independent physical checks, edge conditions and portable report behavior."""

import json
import math
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pytest

from theatryx.contracts import NoParameters
from theatryx.studio import StudyResult, VerificationReport, fidelity_study, run_study, verify_study
from theatryx.studio.fidelity import projection, sunlight, transfer
from theatryx.studio.models import Optics
from theatryx.studio.planning import ResourceInputs, Slot, Timeline, resources
from theatryx.studio.server import Library
from theatryx.studio.study_api import handle


def test_off_axis_equator():
    # Equatorial section is a circle. Compute the GSD from the central-angle derivative.
    alpha = math.radians(38)
    ratio = 6978137 / 6378137
    pixel = 5e-5
    derivative = ratio * math.cos(alpha) / math.sqrt(1 - (ratio * math.sin(alpha)) ** 2) - 1
    expected = 6378137 * derivative * pixel
    camera = Optics(focal_mm=100, pixel_um=5, width_px=6000, height_px=4000, exposure_ms=1)
    result = projection(
        np.array([[6978137.0, 0, 0]]),
        np.array([[-math.cos(alpha), math.sin(alpha), 0]]),
        np.array([[0.0, 1, 0]]),
        camera,
    )
    assert result["ground_x_m"][0] == pytest.approx(expected, rel=0.005)
    assert result["ground_y_m"][0] < expected
    assert result["incidence_deg"][0] == pytest.approx(
        math.degrees(math.asin(ratio * math.sin(alpha))), abs=0.001
    )


def test_partial_shadow():
    # A ray tangent to the equator crosses the Sun centre.
    angle = math.asin(6378137 / 7000000)
    pos = np.array([[7000000.0, 0, 0]])
    sun = pos + 149597870700 * np.array([[-math.cos(angle), math.sin(angle), 0]])
    assert sunlight(pos, sun)[0] == pytest.approx(0.5, abs=0.002)


def test_continuous_and_interrupted():
    segments = [(0.0, 2.0, 8.0), (3.0, 7.0, 16.0)]
    elapsed, sent = transfer(segments, 0, 7, 10)
    assert (elapsed, sent) == (2.0, 2.0)
    assert transfer(segments, 3, 7, 10 - sent) == (4.0, 8.0)
    assert transfer(segments, 3, 6, 10 - sent) == (3.0, 6.0)


def test_resource_balance_at_rate_change():
    study = fidelity_study().designs["Baseline / 100 mm"]

    def slot(start, end, radio):
        return Slot(
            request="survey",
            sensor="downlink" if radio else "camera",
            target="receiver" if radio else "coast",
            platform="surveyor",
            begin=start,
            end=end,
            mb=60.0,
            transfer=radio,
        )

    schedule = Timeline(
        span=study.interval, slots=[slot(0.0, 60.0, False), slot(60.0, 220.0, True)]
    )
    ctx = ResourceInputs(study=study, timeline=schedule)
    # 20 MB at 2 Mbit/s, 40 MB at 4 Mbit/s. Eclipse consumes 1 Wh plus 6 Wh acquisition.
    result = resources(
        ctx,
        NoParameters(),
        rate_curves={("downlink", "receiver"): [(60.0, 140.0, 2.0), (140.0, 220.0, 4.0)]},
        sunlight_cache={"surveyor": [(0.0, 3600.0, 0.0), (3600.0, 10800.0, 1.0)]},
    )
    assert not result.failure
    rows = result.trace["surveyor"]
    assert [r["storage_mb"] for r in rows[:4]] == pytest.approx([0, 60, 40, 0], abs=0.01)
    assert rows[-1]["battery_wh"] == pytest.approx(8, abs=0.01)


def test_bundle_preserves_snapshot(tmp_path):
    lib = Library(tmp_path)
    key = handle(lib, "run", {"study": fidelity_study().model_dump(), "detail": "summary"})["id"]
    data = {"id": key}
    source = handle(lib, "snapshot", data)[1]
    result = StudyResult.model_validate_json(source)
    report = verify_study(result)
    handle(lib, "attach", {**data, "report": report.model_dump()})
    assert handle(lib, "snapshot", data)[1] == source
    bundle = handle(
        lib, "export", {**data, "format": "zip", "query": {"provider": "verification"}}
    )[1]
    with ZipFile(BytesIO(bundle)) as z:
        assert z.read("study.json") == source
        assert VerificationReport.model_validate_json(z.read("verification.json")).applies_to(
            result
        )
        assert json.loads(z.read("selection.json"))["rows"]
    bad = report.model_dump()
    bad["references"] = [
        dict(quantity="test", residuals=[[0.0, 1.0]], tolerance=0.5, **{"pass": True})
    ]
    with pytest.raises(ValueError):
        handle(lib, "attach", {**data, "report": bad})


def test_unsupported_campaign():
    from theatryx.studio import example_study

    report = verify_study(run_study(example_study("campaign")))
    assert report.status == "unsupported"
    assert not report.recommendation


def test_import_studio_without_science_dependencies():
    import subprocess
    import sys

    script = """
import sys
for name in ('numpy','astropy','sgp4','erfa'):
    sys.modules[name]=None
from theatryx.studio import studio_registry
from theatryx.errors import MissionError
try:
    studio_registry('4')
except MissionError as error:
    assert error.code=='studio_dependency'
else:
    raise AssertionError('Studio dependencies must be checked at activation')
"""
    subprocess.run([sys.executable, "-c", script], check=True)
