"""Versioned recipes for synthetic offline studies. No catalog or network reads."""

from importlib.resources import files
from typing import Any

from ..errors import MissionError
from .models import Scenario

_LIBRARY = [
    (
        "constellation35",
        "Trade study",
        "Spacecraft",
        "Constellation Coverage Study",
        "How long is the worst blackout for a 35-spacecraft fleet?",
        "Widen the nadir half-angle from 20 to 35 degrees.",
        "Compare the union of access intervals and the longest gap over one day.",
    ),
    (
        "regional480",
        "Trade study",
        "Spacecraft",
        "Regional Network Optimization",
        "Can 24 spacecraft deliver two collections each across 20 sites in a day?",
        "Use Summary. Increase storage from 100 to 150 MB and battery capacity from 15 to 20 Wh.",
        "Check deliveries, storage peaks, energy reserves and rejected requests.",
    ),
    (
        "robustness25",
        "Trade study",
        "Spacecraft",
        "Mission Robustness Campaign",
        "How often do five spacecraft deliver at least five collections by the deadline?",
        "Run 25 seeded trials in Summary. Vary station mask, first battery charge and radio rate.",
        "Inspect compliance, delivery percentiles and failures. Replay a trial in Full.",
    ),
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
    (
        "agile",
        "Trade study",
        "Spacecraft",
        "Agile imaging",
        "Can the payload keep up?",
        "Increase maximum tracking rate from 0.05 to 1°/s.",
        "Compare usable and geometric windows.",
    ),
    (
        "optical",
        "Tutorial",
        "Spacecraft",
        "Optical payload selection",
        "How does focal length affect sampling?",
        "Double focal length from 50 to 100 mm.",
        "Compare normal-plane sampling and image width at the same UTC.",
    ),
    (
        "horizon",
        "Trade study",
        "Station",
        "Directional obstruction",
        "Which passes cross a blocked sector?",
        "Raise the northern skyline to 60°.",
        "Inspect the mask, azimuth and elevation margins.",
    ),
    (
        "aircraft",
        "Tutorial",
        "Aircraft",
        "Airborne survey",
        "When is the site under the aircraft?",
        "Double survey height from 1 to 2 km.",
        "Compare window duration and sample size.",
    ),
    (
        "vessel",
        "Trade study",
        "Vessel",
        "Maritime observation",
        "Does the sailing time matter?",
        "Delay departure one hour.",
        "Compare access to the moving vessel.",
    ),
    (
        "vehicle",
        "Tutorial",
        "Vehicle",
        "Mobile ground tracker",
        "Does a stop improve access?",
        "Wait at the starting point before moving.",
        "Inspect the route and tracking windows.",
    ),
    (
        "crosslink",
        "Tutorial",
        "Spacecraft",
        "Spacecraft crosslink",
        "When does Earth obstruct a link?",
        "Increase orbital separation from 10° to 100°.",
        "Inspect Earth clearance and potential radio capacity.",
    ),
    (
        "contact",
        "Trade study",
        "Vehicle",
        "Vehicle contact",
        "How does range change contact duration?",
        "Double maximum range from 2 to 4 km.",
        "Compare usable time at the route crossing.",
    ),
    (
        "competing",
        "Tutorial",
        "Spacecraft",
        "Competing requests",
        "Which collection should run first?",
        "Reverse the priority order and open Planner.",
        "Inspect accepted requests and conflicts.",
    ),
    (
        "power",
        "Trade study",
        "Spacecraft",
        "Power-constrained mission",
        "Can the acquisition preserve battery reserve?",
        "Increase initial charge from 5 to 15 Wh.",
        "Check the energy balance in Planner.",
    ),
    (
        "storage",
        "Trade study",
        "Spacecraft",
        "Storage-constrained mission",
        "Will the data fit?",
        "Raise onboard capacity from 10 to 100 MB.",
        "Check storage in Planner.",
    ),
    (
        "delivery",
        "Trade study",
        "Station",
        "Downlink station selection",
        "Which receiver meets the deadline?",
        "Move the receiving station east.",
        "Compare delivered MB, link margin and completion UTC.",
    ),
    (
        "campaign",
        "Tutorial",
        "Station",
        "Randomized mission campaign",
        "Does the conclusion survive a different mask?",
        "Generate seeded mask variants, then repeat with a 20° baseline.",
        "Inspect coverage percentiles and failures.",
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
            revision="2" if i == "campaign" else "1",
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
    if key in {"constellation35", "regional480", "robustness25"}:
        return scale_example(d, key, variant)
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
    else:
        configure(d, key, variant)
    return Scenario.model_validate(d)


def scale_example(d: dict[str, Any], key: str, alternative: bool) -> Scenario:
    """One day of synthetic observations, including explicitly scoped radio links."""
    from copy import deepcopy

    from . import WalkerDesign, add_constellation

    simple = key == "constellation35"
    planes, members, count = (
        (5, 7, 1) if simple else (3, 8, 20) if key == "regional480" else (1, 5, 7)
    )
    d["interval"]["end"] = "2025-01-02T00:00:00Z"
    a = d["analyses"]["opportunities"]
    a.update(sensors=[], targets=[])
    coast = d["facilities"].pop("coast")
    for i in range(count):
        location = dict(coast["location"], longitude_deg=(-62 + 360 * i / count + 180) % 360 - 180)
        d["facilities"][f"site_{i}"] = dict(coast, name=f"Site {i}", location=location)
    d.update(satellites={}, sensors={})
    design = WalkerDesign(
        pattern="delta",
        planes=planes,
        satellites_per_plane=members,
        phasing=3 if simple else 1 if planes > 1 else 0,
        altitude_km=600,
        inclination_deg=52,
        epoch=d["interval"]["start"],
        ascending_node_deg=0,
        argument_of_latitude_deg=0,
    )
    d = add_constellation(
        Scenario.model_validate(d),
        "Benchmark",
        design,
        sensor_half_angle_deg=(35 if alternative else 20) if simple else None,
    ).model_dump()
    if not simple:
        template = example("delivery").model_dump()
        base = template["engineering"]
        d.update(scenario_version="3", model_version="3")
        e: dict[str, Any] = dict(platforms={}, sensors={}, requests={})
        d["engineering"] = e
        for j, pid in enumerate(d["satellites"]):
            profile = deepcopy(base["platforms"]["surveyor"])
            if alternative:
                profile["storage"]["capacity_mb"] = 150
                profile["power"].update(capacity_wh=20, initial_wh=20)
            e["platforms"][pid] = profile
            # One radio aimed at site 0, one tracking channel per observation site.
            for i, site in enumerate(d["facilities"]):
                source = "camera" if i else "downlink"
                sid = f"link_{j}_{i}"
                d["sensors"][sid] = dict(
                    template["sensors"][source],
                    platform=pid,
                    target=site,
                    name=f"{source} {j} to {site}",
                )
                e["sensors"][sid] = deepcopy(base["sensors"][source])
            for n in range(2):
                target = 1 + (j + n) % (count - 1)
                e["requests"][f"collect_{j}_{n}"] = dict(
                    base["requests"]["survey"],
                    sensor=f"link_{j}_{target}",
                    target=f"site_{target}",
                    priority=2 - n,
                    receiver="site_0",
                    transfer_via=f"link_{j}_0",
                    deadline=d["interval"]["end"],
                )
    d["analyses"]["opportunities"].update(sensors=list(d["sensors"]), targets=list(d["facilities"]))
    return Scenario.model_validate(d)


def configure(d: dict[str, Any], key: str, v: bool) -> None:
    from copy import deepcopy

    d.update(scenario_version="3", model_version="3")
    p: dict[str, Any] = {}
    sensors: dict[str, Any] = {}
    requests: dict[str, Any] = {}
    d["engineering"] = dict(platforms=p, sensors=sensors, requests=requests)
    a = d["analyses"]["opportunities"]
    a.update(sensors=["camera"], targets=["coast"])
    coast = d["facilities"]["coast"]
    camera = d["sensors"]["camera"]
    radio = dict(
        frequency_mhz=2200,
        tx_dbm=40,
        tx_gain_dbi=15,
        rx_gain_dbi=30,
        loss_db=3,
        threshold_dbm=-110,
        rate_mbps=5,
    )
    optics = dict(
        focal_mm=100 if key == "optical" and v else 50,
        pixel_um=5,
        width_px=6000,
        height_px=4000,
        exposure_ms=0.1,
    )

    def mobile(name: str, kind: str, points: list[tuple[str, float, float, float]]) -> None:
        site = deepcopy(coast)
        site.update(name=name.title(), minimum_elevation_deg=0)
        site["location"].update(
            latitude_deg=points[0][1], longitude_deg=points[0][2], ellipsoid_height_m=points[0][3]
        )
        d["facilities"][name] = site
        p[name] = dict(
            kind=kind,
            route=[
                dict(time="2025-01-01T" + t + "Z", latitude_deg=lat, longitude_deg=lon, height_m=h)
                for t, lat, lon, h in points
            ],
        )

    if key == "agile":
        sensors["camera"] = dict(tracking_deg_s=1 if v else 0.05, dwell_s=5)
    elif key == "optical":
        sensors["camera"] = dict(optics=optics)
    elif key == "horizon":
        p["coast"] = dict(horizon=[[0, 60 if v else 5], [90, 5], [270, 5]])
        a.update(sensors=["telescope"], targets=["surveyor"])
    elif key in ("aircraft", "contact"):
        d["interval"]["end"] = "2025-01-01T00:10:00Z"
        a["settings"].update(sample_step_s=1, search_step_s=1)
        if key == "aircraft":
            h = 2000 if v else 1000
            mobile("aircraft", "aircraft", [("00:00:00", 32, -62.2, h), ("00:10:00", 32, -61.8, h)])
            camera.update(platform="aircraft")
            camera["mount"].update(tilt_deg=180, mode="fixed", steering_limit_deg=0)
            sensors["camera"] = dict(optics=optics)
        else:
            mobile("van", "vehicle", [("00:00:00", 32, -62.05, 10), ("00:10:00", 32, -61.95, 10)])
            mobile("rover", "vehicle", [("00:00:00", 32.01, -62, 10), ("00:10:00", 32.01, -62, 10)])
            camera.update(platform="van", name="Mobile terminal")
            camera["mount"].update(steering_limit_deg=120)
            a.update(targets=["rover"])
            sensors["camera"] = dict(radio=radio, max_range_km=4 if v else 2)
    elif key in ("vessel", "vehicle"):
        mobile(
            key,
            key,
            [
                ("00:00:00", 32, -62, 10),
                ("01:00:00", 32, -62 if v else -61.6, 10),
                ("03:00:00", 32, -60.8, 10),
            ],
        )
        if key == "vessel":
            a.update(targets=["vessel"])
        else:
            d["sensors"]["telescope"]["platform"] = "vehicle"
            a.update(sensors=["telescope"], targets=["surveyor"])
    elif key == "crosslink":
        sat = deepcopy(d["satellites"]["surveyor"])
        sat["name"] = "Relay"
        sat["orbit"]["mean_anomaly_deg"] = 130 if v else 40
        d["satellites"]["relay"] = sat
        a.update(targets=["relay"])
        camera.update(name="Crosslink transmitter")
        camera["mount"].update(steering_limit_deg=120)
        sensors["camera"] = dict(radio=radio)
    elif key == "campaign":
        a.update(sensors=["telescope"], targets=["surveyor"])
        coast["minimum_elevation_deg"] = 20 if v else 5
    else:
        sensors["camera"] = dict(data_mbps=8, active_w=360, dwell_s=10)
        platform = p["surveyor"] = dict(
            slew_deg_s=5,
            settle_s=1,
            storage=dict(initial_mb=0, capacity_mb=100),
            power=dict(capacity_wh=15, initial_wh=15, reserve_wh=4, generation_w=1, idle_w=1),
        )
        req = requests["survey"] = dict(sensor="camera", target="coast", duration_s=60, priority=2)
        if key == "competing":
            sensors["camera"]["cooldown_s"] = 10800
            requests["repeat"] = {**req, "priority": 3 if v else 1}
        elif key == "power":
            platform["power"]["initial_wh"] = 15 if v else 5
        elif key == "storage":
            platform["storage"]["capacity_mb"] = 100 if v else 10
        elif key == "delivery":
            site = deepcopy(coast)
            site.update(name="Downlink station")
            if v:
                site["location"].update(latitude_deg=40, longitude_deg=20)
            d["facilities"]["receiver"] = site
            d["sensors"]["downlink"] = {**camera, "name": "Radio", "target": "receiver"}
            camera["target"] = "coast"
            sensors["downlink"] = dict(radio=radio)
            a.update(sensors=["camera", "downlink"], targets=["coast", "receiver"])
            req.update(
                transfer_via="downlink",
                receiver="receiver",
                deadline="2025-01-01T00:10:00Z",
                interruption="resume",
            )
