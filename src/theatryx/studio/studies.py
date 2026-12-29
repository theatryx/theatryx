"""Versioned recipes for synthetic offline studies. No catalog or network reads."""

from importlib.resources import files
from typing import Any

from ..errors import MissionError
from .models import Scenario

_LIBRARY = [
    (
        "first",
        "Tutorial",
        "Spacecraft",
        "First observation",
        "Which sensor sees which target?",
        "Inspect entry and exit in Windows. Change the sample interval from 60 to 30 seconds.",
        "Expect denser samples with the same model 1 event search.",
    ),
    (
        "camera",
        "Tutorial",
        "Spacecraft",
        "Camera field of view",
        "Why are there no imaging windows?",
        "Widen the fixed nadir half-angle from 15° to 40°.",
        "Inspect the sensor margin in Geometry. Look for a new window.",
    ),
    (
        "short",
        "Tutorial",
        "Station",
        "A missed short pass",
        "Can a coarse event search miss a pass?",
        "Switch observation model 1 to 2. Then independently refine the 20 s search to 1 s.",
        "Check the sample warning and the short pass above the 59.7° mask.",
    ),
    (
        "mask",
        "Trade study",
        "Station",
        "Elevation mask",
        "How much access does an obstruction cost?",
        "Raise the coastal mask from 5° to 20°.",
        "Compare both directions and the lost time for Surveyor.",
    ),
    (
        "network",
        "Trade study",
        "Station",
        "Ground network expansion",
        "Will another station reduce the longest gap?",
        "Enable the eastern tracker at 40° N, 20° E.",
        "Compare union coverage and the longest gap for Surveyor.",
    ),
    (
        "revisit",
        "Trade study",
        "Constellation",
        "Constellation revisit",
        "Does doubling the fleet halve the gap?",
        "Activate the second plane of three nadir sensors.",
        "Look for additional coverage and check whether the longest gap changes.",
    ),
]


def examples() -> list[dict[str, str]]:
    return [
        dict(
            id=i,
            kind=k,
            platform=p,
            title=t,
            question=q,
            change=c,
            expected=e,
            revision="1",
            analysis="opportunities",
        )
        for i, k, p, t, q, c, e in _LIBRARY
    ]


def example(key: str, variant: bool = False) -> Scenario:
    from . import WalkerDesign, add_constellation, read_scenario

    meta = next((e for e in examples() if e["id"] == key), None)
    if not meta:
        raise MissionError("unknown_example", f"Unknown example {key!r}")
    base = read_scenario(files(__package__).joinpath("example.scenario.yaml").read_bytes())
    d: dict[str, Any] = base.model_dump()
    d["name"] = meta["title"] + " · r" + meta["revision"]
    a = d["analyses"]["opportunities"]
    a["name"] = meta["title"]
    coast = d["facilities"]["coast"]
    if key == "first":
        a["settings"]["sample_step_s"] = 30 if variant else 60
    elif key == "camera":
        a.update(sensors=["camera"], targets=["coast"])
        d["sensors"]["camera"]["mount"].update(
            mode="fixed", steering_limit_deg=0, half_angle_deg=40 if variant else 15
        )
    elif key == "short":
        d["interval"]["end"] = "2025-01-01T00:10:00Z"
        a.update(sensors=["telescope"], targets=["surveyor"])
        a["settings"]["sample_step_s"] = 1
        coast["minimum_elevation_deg"] = 59.7
        d["model_version"] = "2" if variant else "1"
    elif key == "mask":
        coast["minimum_elevation_deg"] = 20 if variant else 5
    elif key == "network":
        d["facilities"]["east"] = {
            **coast,
            "name": "Eastern station",
            "location": {**coast["location"], "latitude_deg": 40, "longitude_deg": 20},
        }
        d["sensors"]["east_tracker"] = {
            **d["sensors"]["telescope"],
            "name": "Eastern tracker",
            "platform": "east",
        }
        a.update(
            sensors=["telescope", "east_tracker"] if variant else ["telescope"],
            targets=["surveyor"],
        )
    elif key == "revisit":
        d["interval"]["end"] = "2025-01-01T12:00:00Z"
        d.update(sensors={}, satellites={})
        a.update(sensors=[], targets=["coast"])
        design = WalkerDesign(
            pattern="delta",
            planes=2,
            satellites_per_plane=3,
            phasing=1,
            altitude_km=600,
            inclination_deg=52,
            epoch=d["interval"]["start"],
            ascending_node_deg=15,
            argument_of_latitude_deg=30,
        )
        d = add_constellation(
            Scenario.model_validate(d), "Revisit", design, sensor_half_angle_deg=55
        ).model_dump()
        d["analyses"]["opportunities"]["sensors"] = list(d["sensors"])[: 6 if variant else 3]
    return Scenario.model_validate(d)
