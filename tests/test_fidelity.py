"""Release acceptance tests for the engineering fidelity models."""

import math

import numpy as np
import pytest

from theatryx.studio import example, example_study, run_study
from theatryx.studio.fidelity import j2_rates, projection, sunlight, transfer
from theatryx.studio.models import Scenario
from theatryx.studio.verification import VerificationReport, compare, verify_study


def test_j2():
    # Retrograde sun-synchronous reference, a=7000 km, e=0.
    node, _, _ = j2_rates(7000000, 0, math.radians(97.87377))
    assert math.degrees(node) * 86400 == pytest.approx(0.9856, abs=0.001)
    assert abs(j2_rates(7000000, 0, math.pi / 2)[0]) < 1e-16


def test_projection():
    from theatryx.studio.models import Optics

    camera = Optics(focal_mm=100, pixel_um=5, width_px=6000, height_px=4000, exposure_ms=1)
    p = np.array([[6978137.0, 0, 0]])
    d = np.array([[-1.0, 0, 0]])
    a = np.array([[0.0, 1, 0]])
    g = projection(p, d, a, camera)
    assert g["ground_x_m"][0] == pytest.approx(30, rel=1e-5)
    assert g["ground_y_m"][0] == pytest.approx(30, rel=1e-5)
    assert g["incidence_deg"][0] == pytest.approx(0)
    assert projection(p, -d, a, camera)["ground_valid"][0] == 0


def test_shadow():
    p = np.array([[7000000.0, 0, 0], [-7000000.0, 0, 0]])
    s = np.array([[149597870700.0, 0, 0]] * 2)
    assert sunlight(p, s).tolist() == [1, 0]


def test_rate_transfer():
    assert transfer([(0, 4, 8), (4, 8, 16)], 1, 8, 7) == pytest.approx((5, 7))
    assert transfer([(0, 4, 8), (4, 8, 16)], 1, 5, 10) == pytest.approx((4, 5))


def test_reference():
    assert compare("range_m", [0.0, 2.0], [0.0, 3.0], 1)["pass"]
    assert not compare("range_m", [0.0, 2.0], [0.0, 3.01], 1)["pass"]
    with pytest.raises(ValueError):
        compare("range_m", [], [], 1)


def test_guard():
    obj = example("delivery").model_dump()
    obj["satellites"]["surveyor"]["orbit"]["propagator"] = "j2"
    with pytest.raises(ValueError):
        Scenario.model_validate(obj)
    obj.update(scenario_version="4", model_version="4")
    assert Scenario.model_validate(obj).model_version == "4"


def test_inconclusive():
    study = example_study("short")
    result = run_study(study)
    report = verify_study(result)
    assert report.status == "inconclusive"
    assert report.recommendation is None
    assert VerificationReport.model_validate_json(report.model_dump_json()) == report
    assert not report.applies_to(run_study(example_study("first")))
