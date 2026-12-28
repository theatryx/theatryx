"""Compile explicit bindings and execute each capability once in dependency order."""

import hashlib
import json
import platform
from dataclasses import dataclass
from functools import lru_cache
from graphlib import CycleError, TopologicalSorter
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, TypeVar

from pydantic import ValidationError

from .contracts import Capability, Contract, Registry
from .errors import MissionError
from .mission import Mission, validation_message


@dataclass
class _Invocation:
    name: str
    package: Capability[Any, Any, Any]
    parameters: Contract
    literals: dict[str, Contract]
    upstream: dict[str, str]


Model = TypeVar("Model", bound=Contract)


def _validated(model: type[Model], value: object, location: str) -> Model:
    try:
        return model.model_validate(value)
    except ValidationError as exc:
        raise MissionError("invalid_value", validation_message(exc), location) from exc


def _compile(mission: Mission, registry: Registry) -> list[_Invocation]:
    selected = {
        name: registry.get(step.package, step.version) for name, step in mission.steps.items()
    }
    graph: TopologicalSorter[str] = TopologicalSorter()
    invocations = {}
    used_inputs = set()
    for name, step in mission.steps.items():
        package = selected[name]
        ports = package.ports()
        if step.inputs.keys() != ports.keys():
            raise MissionError(
                "invalid_ports", f"Expected {sorted(ports)}, received {sorted(step.inputs)}", name
            )
        parameters = _validated(package.parameters, step.parameters, f"{name}.parameters")
        literals = {}
        upstream = {}
        for port, ref in step.inputs.items():
            source, key = ref.split(".")
            where = f"{name}.inputs.{port}"
            if source == "inputs":
                if key not in mission.inputs:
                    raise MissionError("missing_input", f"Unknown input {key!r}", where)
                literals[port] = _validated(ports[port], mission.inputs[key], where)
                used_inputs.add(key)
            else:
                if key not in selected:
                    raise MissionError("missing_step", f"Unknown step {key!r}", where)
                if selected[key].output is not ports[port]:
                    raise MissionError(
                        "incompatible_contract", f"{ref} must produce {ports[port].__name__}", where
                    )
                upstream[port] = key
        if not upstream:
            _validated(package.inputs, literals, f"{name}.inputs")
        graph.add(name, *upstream.values())
        invocations[name] = _Invocation(name, package, parameters, literals, upstream)
    unused = mission.inputs.keys() - used_inputs
    if unused:
        raise MissionError("unused_input", f"Inputs have no consumer: {sorted(unused)}")
    try:
        graph.prepare()
    except CycleError as exc:
        raise MissionError("dependency_cycle", " -> ".join(exc.args[1])) from exc
    ordered: list[_Invocation] = []
    while graph.is_active():
        ready = sorted(graph.get_ready())
        ordered.extend(invocations[name] for name in ready)
        graph.done(*ready)
    return ordered


def validate(mission: Mission, registry: Registry) -> list[str]:
    """Compile without running package calculations. Return the planned step names."""
    snapshot = _validated(Mission, mission, "mission")
    return [step.name for step in _compile(snapshot, registry)]


def _hash(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def _source_digest() -> str:
    """Hash the installed first-party Python sources once per process."""
    root = Path(__file__).parent
    paths = sorted(p for folder in (root, root / "studio") for p in folder.glob("*.py"))
    return _hash(
        {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    )


def run(mission: Mission, registry: Registry) -> dict[str, Any]:
    mission = _validated(Mission, mission, "mission")
    plan = _compile(mission, registry)
    distributions = {
        "theatryx",
        "pydantic",
        "pydantic-core",
        "PyYAML",
        "annotated-types",
        "typing-extensions",
    }
    # Optional Pydantic components differ by installed minor release.
    try:
        version("typing-inspection")
    except PackageNotFoundError:
        pass
    else:
        distributions.add("typing-inspection")
    for step in plan:
        distributions.update(step.package.dependencies)
    try:
        software = {dist: version(dist) for dist in sorted(distributions)}
    except PackageNotFoundError as exc:
        raise MissionError("missing_distribution", str(exc)) from exc

    values: dict[str, Contract] = {}
    steps = {}
    for step in plan:
        package = step.package
        bindings = {port: value.model_dump() for port, value in step.literals.items()}
        bindings.update(
            {port: values[source].model_dump() for port, source in step.upstream.items()}
        )
        arguments = _validated(package.inputs, bindings, step.name)
        try:
            product = package.execute(arguments, step.parameters)
            if type(product) is not package.output:
                raise TypeError(f"Expected output type {package.output.__name__}")
            checked = _validated(package.output, product.model_dump(), step.name)
            values[step.name] = checked
            output_data = checked.model_dump(mode="json")
        except MissionError:
            raise
        except Exception as exc:
            raise MissionError("execution_failed", str(exc), step.name) from exc
        steps[step.name] = {
            "package": package.id,
            "version": package.version,
            "bindings": mission.steps[step.name].inputs,
            "parameters": step.parameters.model_dump(mode="json"),
            "assumptions": list(package.assumptions),
            "limitations": list(package.limitations),
            "verification": list(package.verification),
            "output": output_data,
        }
    return {
        "status": "success",
        "mission_id": mission.id,
        "schema_version": mission.schema_version,
        "mission_sha256": _hash(mission.model_dump()),
        "input_sha256": {key: _hash(data) for key, data in mission.inputs.items()},
        "execution_order": [step.name for step in plan],
        "steps": steps,
        "environment": {
            "theatryx_python_sha256": _source_digest(),
            "python": platform.python_version(),
            "implementation": platform.python_implementation(),
            "system": platform.system(),
            "machine": platform.machine(),
            "distributions": software,
        },
    }
