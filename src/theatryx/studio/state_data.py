"""Sample sensor pairs at report times with the analysis trajectory provider."""

from typing import Any

import numpy as np
from astropy.coordinates import EarthLocation

from ..contracts import Capability, Contract, NoParameters
from .engineering import Endpoint, Motion
from .models import PlatformProfile, Scenario
from .routes import time_delta


class Evidence(Contract):
    scenario: Scenario
    report: dict[str, Any]


class Inputs(Contract):
    evidence: Evidence


class Tracks(Contract):
    states: list[dict[str, Any]]
    relative: list[dict[str, Any]]


def calculate(inputs: Inputs, _: NoParameters) -> Tracks:
    s, r = inputs.evidence.scenario, inputs.evidence.report
    span = s.analyses[r["analysis_id"]].interval or s.interval
    tracks = {}
    states = []
    relative = []
    for key, pair in r["pairs"].items():
        target = pair["target"]
        pid = s.sensors[pair["sensor"]].platform
        times = tuple(sample["time"] for sample in r["result"]["steps"][key]["output"]["samples"])
        if not times:
            continue
        t = np.array([time_delta(span.start, v) for v in times])
        for k in (pid, target):
            if (k, times) in tracks:
                continue
            profile = (s.engineering.platforms if s.engineering else {}).get(k, PlatformProfile())
            motion = Motion(
                Endpoint(
                    body=s.facilities.get(k) or s.satellites[k],
                    profile=profile,
                    orientation=s.earth_orientation if k in s.satellites else None,
                ),
                span,
            )
            p = motion.attitude(t, motion.pose(t))
            tracks[k, times] = p.pos
            lon, lat, height = EarthLocation.from_geocentric(*p.pos.T, unit="m").to_geodetic()
            velocity = np.gradient(p.pos, t, axis=0) if len(t) > 1 else None
            for i, utc in enumerate(times):
                row: dict[str, Any] = dict(
                    platform=k,
                    time=utc,
                    latitude_deg=float(lat.deg[i]),
                    longitude_deg=float(lon.deg[i]),
                    height_m=float(height.value[i]),
                )
                for j, axis in enumerate("xyz"):
                    row[axis + "_m"] = float(p.pos[i, j])
                    row["v" + axis + "_mps"] = (
                        float(velocity[i, j]) if velocity is not None else None
                    )
                    for name, v in (("vertical", p.up), ("first", p.first), ("second", p.second)):
                        row[name + "_" + axis] = float(v[i, j])
                states.append(row)
        delta = tracks[target, times] - tracks[pid, times]
        distance = np.linalg.norm(delta, axis=1)
        rate = np.gradient(distance, t) if len(t) > 1 else None
        for i, utc in enumerate(times):
            relative.append(
                dict(
                    **pair,
                    time=utc,
                    platform=pid,
                    dx_m=float(delta[i, 0]),
                    dy_m=float(delta[i, 1]),
                    dz_m=float(delta[i, 2]),
                    range_m=float(distance[i]),
                    range_rate_mps=float(rate[i]) if rate is not None else None,
                )
            )
    return Tracks(states=states, relative=relative)


STATE = Capability(
    "studio.state_series",
    "1",
    "Stored platform and pair states",
    Inputs,
    NoParameters,
    Tracks,
    calculate,
    ("ITRS metres, UTC, WGS 84. Differences are target minus observer.",),
    ("Rates estimated from adjacent samples.",),
    ("docs/MISSION.md", "tests/test_decisions.py"),
    dependencies=("numpy", "astropy", "sgp4"),
    license_expression="Apache-2.0",
)


def sample_states(
    s: Scenario, r: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    result = STATE.execute(Inputs(evidence=Evidence(scenario=s, report=r)), NoParameters())
    return result.states, result.relative
