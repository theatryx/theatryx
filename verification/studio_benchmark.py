"""Run one synthetic Studio workload in an isolated interpreter and emit a JSON measurement.

Use the installed Studio distribution, for example
python -I verification/studio_benchmark.py --case walker35
"""

import argparse
import hashlib
import json
import platform
import sys
import time
from importlib.metadata import version
from importlib.resources import files
from typing import Any

from theatryx import MissionError
from theatryx.studio import Scenario, WalkerDesign, add_constellation, read_scenario, run_analysis

# Explicit synthetic workloads, not proposed operational designs.
CASES = {
    "coastal": (0, 0, 0),
    "walker35": (5, 7, 1),
    "regional": (3, 8, 20),
    "stress": (10, 10, 10),
}


def workload(name: str) -> Scenario:
    study = read_scenario(files("theatryx.studio").joinpath("example.scenario.yaml").read_bytes())
    if name == "coastal":
        return study
    planes, members, count = CASES[name]
    d = study.model_dump()
    d["interval"]["end"] = "2025-01-02T00:00:00Z"
    d["satellites"] = {}
    d["sensors"] = {}
    analysis = d["analyses"]["opportunities"]
    analysis.update(sensors=[], targets=[])
    coast = d["facilities"].pop("coast")
    for i in range(count):
        # Keep the coastal station as the first site. Sweep east at its latitude.
        location = dict(coast["location"], longitude_deg=(-62 + 360 * i / count + 180) % 360 - 180)
        d["facilities"][f"site_{i}"] = dict(coast, name=f"Site {i}", location=location)
    design = WalkerDesign(
        pattern="delta",
        planes=planes,
        satellites_per_plane=members,
        phasing=3 if name == "walker35" else 1,
        altitude_km=600,
        inclination_deg=52,
        epoch=study.interval.start,
        ascending_node_deg=0,
        argument_of_latitude_deg=0,
    )
    fleet = add_constellation(
        Scenario.model_validate(d), "Benchmark", design, sensor_half_angle_deg=20
    )
    d = fleet.model_dump()
    d["analyses"]["opportunities"].update(
        sensors=list(fleet.sensors), targets=list(fleet.facilities)
    )
    return Scenario.model_validate(d)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, choices=CASES)
    name = parser.parse_args().case
    scenario = workload(name)
    analysis = scenario.analyses["opportunities"]
    record: dict[str, Any] = dict(
        case=name,
        python=platform.python_version(),
        system=platform.system(),
        machine=platform.machine(),
        version=version("theatryx"),
        model_version=scenario.model_version,
        scenario_sha256=hashlib.sha256(scenario.model_dump_json().encode()).hexdigest(),
        pairs=sum(1 for _ in scenario.pairs(analysis)),
        seconds=scenario.interval.seconds,
        settings=analysis.settings.model_dump(),
    )
    start = time.perf_counter()
    try:
        report = run_analysis(scenario, "opportunities")
    except MissionError as exc:
        record.update(status="error", code=exc.code, message=str(exc))
    else:
        record.update(status="success")
    record["elapsed_s"] = time.perf_counter() - start
    if record["status"] == "success":
        record.update(
            mission_sha256=report["result"]["mission_sha256"],
            coverage=report["coverage"]["steps"]["coverage"]["output"]["targets"],
        )
    print(json.dumps(record, sort_keys=True, allow_nan=False))
    if record["status"] != "success":
        sys.exit(1)


if __name__ == "__main__":
    main()
