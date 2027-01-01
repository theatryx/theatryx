"""Licensed local integration test. Each reference is generated from elements."""

import json
from pathlib import Path

import numpy as np

from theatryx.studio import example
from theatryx.studio.engineering import Endpoint, Motion
from theatryx.studio.fidelity import light_profile
from theatryx.studio.models import Interval, PlatformProfile
from theatryx.studio.science import Ephemeris
from theatryx.studio.stk_reference import desktop, intervals, samples, satellite, setup


def run():
    scenario = example("delivery")
    surveyor = scenario.satellites["surveyor"]
    span = Interval(start=scenario.interval.start, end="2025-01-02T00:00:00Z")
    all_stats = {}
    with desktop() as root:
        print(root.ExecuteCommand("GetSTKVersion /").Item(0), flush=True)
        setup(root, span)
        cases = [
            {},
            dict(eccentricity=0.03),
            dict(propagator="j2"),
            dict(propagator="j2", inclination_deg=98.0),
        ]
        sats = [
            satellite(root, span, surveyor.orbit.model_copy(update=k), i)
            for i, k in enumerate(cases)
        ]
        root.UnitPreferences.SetCurrentUnit("DateFormat", "EpSec")
        for sat, opts in zip(sats, cases, strict=True):
            o = surveyor.orbit.model_copy(update=opts)
            ref = samples(sat, "Cartesian Position/ICRF", span.seconds, 60.0)
            v = samples(sat, "Cartesian Velocity/ICRF", span.seconds, 60.0)
            fixed = samples(sat, "Cartesian Position/Fixed", span.seconds, 60.0)
            ephem = Ephemeris(o, span)
            x, y, _ = ephem.inertial(ref[:, 0])
            f = ephem.state(ref[:, 0])[0]
            stats = {}
            for key, a, b in [
                ("position_m", x, ref),
                ("velocity_m_s", y, v),
                ("fixed_m", f, fixed),
            ]:
                residual = np.linalg.norm(a - b[:, 1:], axis=1)
                stats[key] = [
                    float(residual[0]),
                    float(np.max(residual)),
                    float(np.sqrt(np.mean(residual**2))),
                    float(ref[np.argmax(residual), 0]),
                ]
            print(opts, stats, flush=True)
            if not opts:
                motion = Motion(
                    Endpoint(body=surveyor, profile=PlatformProfile(), orientation=None), span
                )
                times = light_profile(motion, span)
                for label, pred in [
                    ("Sunlight", lambda x: x >= 1 - 1e-8),
                    ("Umbra", lambda x: x <= 1e-8),
                ]:
                    windows = intervals(sat, "Lighting Times/" + label, span.seconds)
                    ours = [[left, right] for left, right, v in times if pred(v)]
                    print(label, len(windows), len(ours), ours[:2], windows[:2], flush=True)
                    if len(windows) == len(ours):
                        stats[label] = float(np.max(np.abs(np.asarray(windows) - np.asarray(ours))))
            all_stats[str(opts)] = stats
    Path("build/rc005/orbit-residuals.json").write_text(json.dumps(all_stats, indent=2))
    for k, stats in all_stats.items():
        assert stats["position_m"][1] <= (100 if "j2" in k else 1)
        if "j2" not in k:
            assert stats["velocity_m_s"][1] <= 0.001
    assert max(all_stats["{}"][k] for k in ["Sunlight", "Umbra"]) <= 1


if __name__ == "__main__":
    run()
