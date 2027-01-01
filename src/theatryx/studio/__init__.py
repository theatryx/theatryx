"""Public SDK for local Studio scenarios."""

import hashlib
import math
from dataclasses import replace
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from .. import Mission, MissionError, Registry, builtin_registry, run
from ..mission import MAX_BYTES, Step, parse_document, validation_message
from .catalog import Catalog, Selection, apply_catalog
from .constellations import WALKER, WalkerDesign, WalkerLayout
from .coverage import COVERAGE
from .decisions import (
    ASSESS,
    DashboardTemplate,
    Objective,
    Requirement,
    Study,
    StudyResult,
    estimate_study,
    example_study,
    replay_variant,
    run_study,
)
from .demonstrations import fidelity_study
from .execution import (
    WORK_LIMIT,
    Cancel,
    Detail,
    Progress,
    checkpoint,
    execution,
    never,
    silent,
    validate_detail,
)
from .exports import export_study
from .models import MAX_SCENE_SATELLITES, ConstellationMember, Mount, Orbit, Scenario, Sensor
from .providers import DataProvider, DataQuery, list_providers, query_data
from .reports import COMPARE
from .routes import generate_route
from .stk import apply_stk, preview_stk
from .studies import example, examples
from .trade_analysis import compare_trade, query_trade, trade_example, verify_trade
from .trade_exports import export_trade
from .trades import TradeResult, TradeStudy, preview_trade, replay_trade, run_trade
from .variants import campaign, generate
from .verification import VerificationReport, verify_study

__all__ = [
    "TradeStudy",
    "TradeResult",
    "preview_trade",
    "run_trade",
    "compare_trade",
    "query_trade",
    "verify_trade",
    "trade_example",
    "replay_trade",
    "export_trade",
    "VerificationReport",
    "verify_study",
    "fidelity_study",
    "export_study",
    "examples",
    "DashboardTemplate",
    "Requirement",
    "Objective",
    "Study",
    "StudyResult",
    "run_study",
    "example_study",
    "estimate_study",
    "replay_variant",
    "DataQuery",
    "DataProvider",
    "query_data",
    "list_providers",
    "generate",
    "generate_route",
    "campaign",
    "plan",
    "example",
    "Catalog",
    "Selection",
    "apply_catalog",
    "Scenario",
    "WalkerDesign",
    "add_constellation",
    "apply_stk",
    "preview_stk",
    "load_scenario",
    "read_scenario",
    "scenario_yaml",
    "run_analysis",
    "scene_paths",
    "studio_registry",
]


def plan(
    report: dict[str, Any],
    goal: str = "priority",
    *,
    cancel: Cancel = never,
    progress: Progress = silent,
) -> dict[str, Any]:
    """Schedule the opportunities in a completed engineering analysis."""
    from .planning import plan as execute

    progress(dict(phase="Scheduling", completed=0, total=1))
    with execution(cancel, progress, 0):
        checkpoint()
        return execute(report, goal)


def read_scenario(raw: bytes) -> Scenario:
    try:
        return Scenario.model_validate(parse_document(raw))
    except ValidationError as exc:
        raise MissionError("invalid_scenario", validation_message(exc)) from exc
    except (ValueError, yaml.YAMLError) as exc:
        raise MissionError("invalid_scenario", str(exc)) from exc


def load_scenario(path: str | Path) -> Scenario:
    with Path(path).open("rb") as stream:
        return read_scenario(stream.read(MAX_BYTES + 1))


def scenario_yaml(scenario: Scenario) -> str:
    compact = scenario.model_dump_json()
    if len(compact.encode()) > MAX_BYTES:
        raise MissionError("scenario_size", "Native scenario exceeds 4 MiB")
    rendered = yaml.safe_dump(scenario.model_dump(), sort_keys=False, allow_unicode=True)
    return rendered if len(rendered.encode()) <= MAX_BYTES else compact


def studio_registry(model_version: str = "1") -> Registry:
    """Register one explicitly selected observation model. Playback stays at version 1."""
    if model_version not in {"1", "2", "3", "4"}:
        raise MissionError("version_mismatch", "Unknown observation model version")
    try:
        from .footprint import FOOTPRINT
        from .science import OBSERVATION, PATH, observation
        from .trajectories import OBSERVE, TRACK, observe
    except ModuleNotFoundError as exc:
        raise MissionError(
            "studio_dependency", "Install the Studio extra with pip install 'theatryx[studio]'"
        ) from exc
    registry = builtin_registry()
    from .state_data import STATE

    registry.register(STATE)
    registry.register(ASSESS)
    registry.register(PATH)
    if model_version in {"3", "4"}:
        from .engineering import PROFILE
        from .performance import OPTICS, RADIO
        from .planning import PLANNER, RESOURCES

        registry.register(RADIO)
        registry.register(OPTICS)
        if model_version == "4":
            registry.register(
                replace(
                    PLANNER,
                    version="2",
                    assumptions=(
                        "Variable useful rates integrated over contacts. One active task per platform.",
                    ),
                )
            )
            registry.register(
                replace(
                    RESOURCES,
                    version="2",
                    assumptions=("Ideal storage and batteries with opt-in eclipse charging.",),
                )
            )
        else:
            registry.register(PLANNER)
            registry.register(RESOURCES)
        registry.register(PROFILE)
        from .engineering import engineering_model

        registry.register(engineering_model(model_version))
    elif model_version == "2":
        rule = ("Search and sample times jointly bracket event transitions.",)
        registry.register(
            replace(
                OBSERVATION,
                version="2",
                execute=partial(observation, include_samples=True),
                assumptions=OBSERVATION.assumptions + rule,
            )
        )
        registry.register(
            replace(
                OBSERVE,
                version="2",
                execute=partial(observe, include_samples=True),
                assumptions=OBSERVE.assumptions + rule,
            )
        )
    else:
        registry.register(OBSERVATION)
        registry.register(OBSERVE)
    from .compact import register_summaries

    register_summaries(registry, model_version)
    registry.register(COVERAGE)
    registry.register(COMPARE)
    registry.register(TRACK)
    registry.register(FOOTPRINT)
    registry.register(WALKER)
    return registry


def add_constellation(
    scenario: Scenario,
    name: str,
    design: WalkerDesign,
    *,
    sensor_half_angle_deg: float | None = None,
) -> Scenario:
    """Add all Walker members and optional radial-nadir cones as one validated edit."""
    name = name.strip()
    if not 1 <= len(name) <= 130:
        raise MissionError(
            "constellation_name", "Enter a constellation name of 1 to 130 characters"
        )
    if any(
        isinstance(s, ConstellationMember) and s.constellation.casefold() == name.casefold()
        for s in scenario.satellites.values()
    ):
        raise MissionError("constellation_name", "A constellation already uses this name")
    if len(scenario.satellites) + design.count > MAX_SCENE_SATELLITES:
        raise MissionError(
            "scene_size", f"The scenario would exceed {MAX_SCENE_SATELLITES} satellites"
        )
    mount = (
        Mount(
            mode="fixed",
            half_angle_deg=sensor_half_angle_deg,
            tilt_deg=0,
            bearing_deg=0,
            steering_limit_deg=0,
        )
        if sensor_half_angle_deg is not None
        else None
    )
    mission = Mission(
        schema_version="1",
        id="constellation",
        description="Generate circular constellation design elements",
        inputs={"design": design.model_dump()},
        steps={"layout": Step(package=WALKER.id, version="1", inputs={"design": "inputs.design"})},
    )
    result = run(mission, studio_registry())
    layout = WalkerLayout.model_validate(result["steps"]["layout"]["output"])
    prefix = "fleet_" + hashlib.sha256(name.encode()).hexdigest()[:12]
    data = scenario.model_dump()
    data["scenario_version"] = (
        "4" if data.get("model_version") == "4" else "3" if scenario.engineering else "2"
    )
    occupied = set().union(
        scenario.facilities,
        scenario.satellites,
        scenario.sensors,
        scenario.analyses,
        scenario.sources,
    )
    for p, plane in enumerate(layout.planes, 1):
        for s, orbit in enumerate(plane, 1):
            key = f"{prefix}_p{p:02}_s{s:02}"
            sensor_key = f"{key}_sensor"
            if key in occupied or (mount and sensor_key in occupied):
                raise MissionError(
                    "constellation_id",
                    "A generated object ID is in use. Choose another constellation name.",
                )
            member = ConstellationMember(
                name=f"{name} P{p:02}-S{s:02}", constellation=name, orbit=orbit
            )
            data["satellites"][key] = member.model_dump()
            if mount:
                data["sensors"][sensor_key] = Sensor(
                    name="Nadir sensor", platform=key, mount=mount
                ).model_dump()
    merged = Scenario.model_validate(data)
    if len(merged.model_dump_json().encode()) > MAX_BYTES:
        raise MissionError("scenario_size", "Native scenario exceeds 4 MiB")
    return merged


def sample_conflict(output: dict[str, Any], tolerance_s: float) -> bool:
    """Check sorted samples and windows in linear time, allowing for root refinement."""
    from datetime import timedelta

    tolerance = timedelta(seconds=tolerance_s)
    windows = iter(
        (datetime.fromisoformat(w["start"]), datetime.fromisoformat(w["end"]))
        for w in output["windows"]
    )
    current = next(windows, None)
    for sample in output["samples"]:
        instant = datetime.fromisoformat(sample["time"])
        while current and current[1] < instant - tolerance:
            current = next(windows, None)
        if sample["observable"]:
            if not current or instant + tolerance < current[0]:
                return True
        elif current and current[0] + tolerance < instant < current[1] - tolerance:
            return True
    return False


def _preflight(scenario: Scenario, analysis_id: str, *, detail: Detail = "full") -> dict[str, Any]:
    """Resolve a validated scenario without propagating or recording a study."""
    from .science import MAX_EVALUATIONS

    validate_detail(detail)
    limit = WORK_LIMIT[detail]
    if analysis_id not in scenario.analyses:
        raise MissionError("unknown_analysis", f"Unknown analysis {analysis_id!r}")
    analysis = scenario.analyses[analysis_id]
    missing = (set(analysis.sensors) - scenario.sensors.keys()) | (
        set(analysis.targets) - (scenario.facilities.keys() | scenario.satellites.keys())
    )
    if missing:
        raise MissionError(
            "unresolved_object",
            "Resolve imported objects for this analysis: "
            + ", ".join(scenario.sources[i].name for i in sorted(missing)),
        )
    interval = analysis.interval or scenario.interval

    if datetime.fromisoformat(interval.start) < datetime.fromisoformat(
        scenario.interval.start
    ) or datetime.fromisoformat(interval.end) > datetime.fromisoformat(scenario.interval.end):
        raise MissionError("invalid_interval", "The analysis interval must fit inside the scenario")
    durations = [
        interval.seconds / step
        for step in (analysis.settings.search_step_s, analysis.settings.sample_step_s)
    ]
    if max(durations) > MAX_EVALUATIONS:
        raise MissionError(
            "analysis_size",
            "Each grid is limited to 200,000 steps. Shorten the interval or increase the step.",
        )
    evaluations_per_pair = sum(durations) + 4
    samples_per_pair = math.ceil(durations[1]) + 1
    pairs: list[tuple[str, str]] = []
    for pair in scenario.pairs(analysis):
        if (
            not math.isfinite(evaluations_per_pair)
            or (len(pairs) + 1) * evaluations_per_pair > limit
            or (detail == "full" and (len(pairs) + 1) * samples_per_pair > MAX_EVALUATIONS)
            or len(pairs) >= 2000
        ):
            raise MissionError(
                "analysis_size",
                f"{detail.title()} permits {limit:,} estimated evaluations and 2,000 pairs. "
                "Full retains up to 200,000 samples. Select fewer pairs or shorten the interval. "
                + (
                    "Choose Summary to omit sample and state histories." if detail == "full" else ""
                ),
            )
        pairs.append(pair)
    if scenario.engineering:
        evaluations_per_pair += sum(
            len(p.route) + len(p.attitude) + 2 * len(p.available)
            for p in scenario.engineering.platforms.values()
        ) + sum(2 * len(i.available) for i in scenario.engineering.sensors.values())
        if evaluations_per_pair * len(pairs) > limit:
            raise MissionError("analysis_size", "Reduce timed profiles, interval or pair count.")
    if not pairs:
        raise MissionError("empty_analysis", "Select a sensor and a platform of the opposite type")
    return {
        "interval": interval.model_dump(),
        "duration_s": interval.seconds,
        "pairs": pairs,
        "excluded": len(analysis.sensors) * len(analysis.targets) - len(pairs),
        "estimated": math.ceil(len(pairs) * evaluations_per_pair),
        "limit": limit,
        "detail": detail,
        "retained_samples": len(pairs) * samples_per_pair if detail == "full" else 0,
        "estimated_sample_bytes": len(pairs)
        * samples_per_pair
        * (1100 if scenario.engineering else 240)
        if detail == "full"
        else 0,
    }


def run_analysis(
    scenario: Scenario,
    analysis_id: str,
    *,
    detail: Detail = "full",
    cancel: Cancel = never,
    progress: Progress = silent,
) -> dict[str, Any]:
    """Run all compatible pairs in one pinned Core mission and return its reproducible evidence."""
    from .trajectories import orbit_evidence

    scenario = Scenario.model_validate(scenario.model_dump())
    registry = studio_registry(scenario.model_version)
    plan = _preflight(scenario, analysis_id, detail=detail)
    suffix = "_summary" if detail == "summary" else ""
    analysis = scenario.analyses[analysis_id]
    interval = analysis.interval or scenario.interval
    inputs: dict[str, dict[str, Any]] = {"interval": interval.model_dump()}
    steps = {}
    identities = {}
    for index, (sensor_id, target) in enumerate(plan["pairs"]):
        sensor = scenario.sensors[sensor_id]
        if scenario.engineering:
            from .engineering import bindings

            key = f"pair_{index + 1}"
            identities[key] = {"sensor": sensor_id, "target": target}
            ports = {"interval": "inputs.interval"}
            for port, value in bindings(scenario, sensor_id, target).items():
                ref = (
                    port
                    + "_"
                    + ({"observer": sensor.platform, "target": target, "payload": sensor_id}[port])
                )
                inputs[ref] = value
                ports[port] = "inputs." + ref
            steps[key] = Step(
                package="studio.engineering_observation" + suffix,
                version=scenario.model_version,
                inputs=ports,
                parameters=analysis.settings.model_dump(),
            )
            continue
        ground = sensor.platform in scenario.facilities
        station_id, orbit_id = (sensor.platform, target) if ground else (target, sensor.platform)
        station = scenario.facilities[station_id]
        inputs[f"station_{station_id}"] = station.location.model_dump()
        orbit = scenario.satellites[orbit_id].orbit
        extended = scenario.scenario_version == "2"
        inputs[f"orbit_{orbit_id}"] = (
            {
                "elements": orbit.model_dump(),
                "orientation": scenario.earth_orientation.model_dump()
                if scenario.earth_orientation
                else None,
            }
            if extended
            else orbit.model_dump()
        )
        inputs[f"mount_{sensor_id}"] = sensor.mount.model_dump(
            exclude=set() if extended else {"rectangle"}
        )
        key = f"pair_{index + 1}"
        identities[key] = {"sensor": sensor_id, "target": target}
        steps[key] = Step(
            package=("studio.source_observation" if extended else "studio.observation") + suffix,
            version=scenario.model_version,
            inputs={
                "interval": "inputs.interval",
                "station": f"inputs.station_{station_id}",
                "orbit": f"inputs.orbit_{orbit_id}",
                "mount": f"inputs.mount_{sensor_id}",
            },
            parameters={
                **analysis.settings.model_dump(),
                "ground_sensor": ground,
                "minimum_elevation_deg": station.minimum_elevation_deg,
            },
        )
    mission = Mission(
        schema_version="1", id=analysis_id, description=analysis.name, inputs=inputs, steps=steps
    )
    with execution(cancel, progress, len(identities)):
        checkpoint()
        evidence = run(mission, registry)
        checkpoint()
    progress(dict(phase="Coverage", completed=len(identities), total=len(identities)))
    orbits = {
        key: orbit_evidence(sat.orbit, interval)
        for key, sat in scenario.satellites.items()
        if f"orbit_{key}" in inputs or f"observer_{key}" in inputs or f"target_{key}" in inputs
    }
    warnings: list[str] = []
    windows: dict[str, list[dict[str, str]] | None] = dict.fromkeys(analysis.targets)
    for key, pair in identities.items():
        target = pair["target"]
        output = evidence["steps"][key]["output"]
        step = evidence["steps"][key]
        if step["package"] == "studio.source_observation" + suffix:
            info = orbits[step["bindings"]["orbit"].removeprefix("inputs.orbit_")]
            step["assumptions"] = [info["basis"], *step["assumptions"][1:]]
            step["limitations"] = [
                info["limits"],
                "Ideal independent point observations. No terrain, sensitivity, atmosphere or slew dynamics. Short events and gaps can be missed. Predicted Earth orientation is provisional.",
            ]
            if info["model"] == "Two-body design orbit":
                step["verification"].append("tests/test_studio_science.py")
        if scenario.model_version == "2" and any(
            w["duration_s"] <= 2 * analysis.settings.tolerance_s for w in output["windows"]
        ):
            warnings.append(
                f"{pair['sensor']} to {target}: a short window is near the boundary tolerance. Refine before interpreting grazing contacts."
            )
        if not scenario.engineering and (
            output.get("sample_conflict") or sample_conflict(output, analysis.settings.tolerance_s)
        ):
            warnings.append(
                f"{pair['sensor']} to {target}: samples contradict windows. Coverage is unreliable. Reduce search spacing or choose observation model 2."
            )
        target_windows = windows[target] or []
        target_windows.extend(
            {"start": w["start"], "end": w["end"]}
            for w in evidence["steps"][key]["output"]["windows"]
            if w["start"] != w["end"]
        )
        windows[target] = target_windows
    summary_inputs: dict[str, Any] = {
        "interval": interval.model_dump(),
        "windows": {"targets": windows},
    }
    summary = Mission(
        schema_version="1",
        id="coverage",
        description=analysis.name,
        inputs=summary_inputs,
        steps={
            "coverage": Step(
                package=COVERAGE.id,
                version=COVERAGE.version,
                inputs={"interval": "inputs.interval", "windows": "inputs.windows"},
            )
        },
    )
    return {
        "scenario": scenario.model_dump(),
        **({"detail": "summary"} if suffix else {}),
        "analysis_id": analysis_id,
        "pairs": identities,
        "orbit_evidence": orbits,
        "result": evidence,
        "coverage": run(summary, registry),
        **({"warnings": warnings} if warnings else {}),
    }


def scene_paths(scenario: Scenario) -> dict[str, Any]:
    registry = studio_registry(scenario.model_version)
    mobile = (
        {k: v for k, v in scenario.engineering.platforms.items() if v.route}
        if scenario.engineering
        else {}
    )
    if not scenario.satellites and not mobile:
        return {}
    if len(scenario.satellites) > MAX_SCENE_SATELLITES:
        raise MissionError(
            "scene_size", f"Preview supports up to {MAX_SCENE_SATELLITES} satellites"
        )
    inputs = {"interval": scenario.interval.model_dump()}
    steps = {}
    for key, profile in mobile.items():
        inputs[f"mobile_{key}"] = {
            "body": scenario.facilities[key].model_dump(),
            "orientation": None,
            "profile": profile.model_dump(),
        }
        steps[key] = Step(
            package="studio.motion_profile",
            version="1",
            inputs={"endpoint": f"inputs.mobile_{key}", "interval": "inputs.interval"},
        )
    for key, satellite in scenario.satellites.items():
        extended = not isinstance(satellite.orbit, Orbit) or scenario.earth_orientation is not None
        inputs[f"orbit_{key}"] = (
            {
                "elements": satellite.orbit.model_dump(),
                "orientation": scenario.earth_orientation.model_dump()
                if scenario.earth_orientation
                else None,
            }
            if extended
            else satellite.orbit.model_dump()
        )
        steps[key] = Step(
            package="studio.source_trajectory" if extended else "studio.trajectory",
            version="1",
            inputs={"orbit": f"inputs.orbit_{key}", "interval": "inputs.interval"},
        )
    mission = Mission(
        schema_version="1",
        id="preview",
        description="Scenario playback",
        inputs=inputs,
        steps=steps,
    )
    return {key: step["output"] for key, step in run(mission, registry)["steps"].items()}
