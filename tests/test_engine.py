import hashlib
import json
from dataclasses import replace
from importlib.metadata import version

import pytest

from theatryx import (
    Capability,
    Contract,
    Mission,
    MissionError,
    NoParameters,
    Registry,
    builtin_registry,
    run,
    validate,
)


class Quantity(Contract):
    count: int


class CounterInputs(Contract):
    source: Quantity


def increment(args: CounterInputs, parameters: NoParameters) -> Quantity:
    return Quantity(count=args.source.count + 1)


COUNTER = Capability(
    id="lab.increment",
    version="1",
    description="Increment a dimensionless counter.",
    inputs=CounterInputs,
    parameters=NoParameters,
    output=Quantity,
    execute=increment,
    assumptions=(),
    limitations=(),
    verification=("tests/test_engine.py",),
)


def counter_mission():
    return {
        "id": "counts",
        "schema_version": "1",
        "description": "A small dependency graph.",
        "inputs": {"start": {"count": 3}},
        "steps": {
            name: {"package": "lab.increment", "version": "1", "inputs": {"source": ref}}
            for name, ref in [
                ("last", "steps.first"),
                ("other", "inputs.start"),
                ("first", "inputs.start"),
            ]
        },
    }


def test_independent_registration_and_deterministic_order():
    registry = Registry()
    registry.register(COUNTER)
    assert registry.list() == ["lab.increment"]
    assert "source" in registry.get("lab.increment").describe()["inputs"]["properties"]
    raw = counter_mission()
    first = run(Mission.model_validate(raw), registry)
    raw["steps"] = dict(reversed(raw["steps"].items()))
    assert run(Mission.model_validate(raw), registry) == first
    assert first["execution_order"] == ["first", "other", "last"]
    assert first["steps"]["last"]["output"] == {"count": 5}
    with pytest.raises(MissionError) as exc:
        registry.register(COUNTER)
    assert exc.value.code == "duplicate_package"


def test_cycle_has_diagnostics_before_execution():
    raw = counter_mission()
    raw["steps"]["first"]["inputs"]["source"] = "steps.last"
    registry = Registry()
    registry.register(COUNTER)
    with pytest.raises(MissionError, match="last") as exc:
        run(Mission.model_validate(raw), registry)
    assert exc.value.code == "dependency_cycle"


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("package", "missing", "unknown_package"),
        ("version", "999", "version_mismatch"),
        ("inputs", {}, "invalid_ports"),
        ("inputs", {"visibility": "steps.absent"}, "missing_step"),
        ("inputs", {"visibility": "inputs.absent"}, "missing_input"),
        ("parameters", {"anything": 4}, "invalid_value"),
    ],
)
def test_errors_are_structured(mission, field, value, code):
    raw = mission.model_dump()
    raw["steps"]["summary"][field] = value
    with pytest.raises(MissionError) as exc:
        validate(Mission.model_validate(raw), builtin_registry())
    assert exc.value.as_dict()["code"] == code
    assert exc.value.location


def test_incompatible_dependency(mission):
    raw = mission.model_dump()
    raw["steps"]["elevation"]["inputs"]["track"] = "steps.summary"
    with pytest.raises(MissionError) as exc:
        validate(Mission.model_validate(raw), builtin_registry())
    assert exc.value.code == "incompatible_contract"


def test_all_literals_and_parameters_checked_before_calculation():
    def forbidden(*args):
        pytest.fail("Package executed before compilation finished")

    registry = Registry()
    registry.register(replace(COUNTER, execute=forbidden))
    raw = counter_mission()
    raw["steps"]["last"]["parameters"] = {"typo": 1}
    with pytest.raises(MissionError, match="typo"):
        run(Mission.model_validate(raw), registry)


def test_invalid_package_result_is_a_step_error():
    registry = Registry()
    registry.register(replace(COUNTER, execute=lambda *_: NoParameters()))
    with pytest.raises(MissionError) as exc:
        run(Mission.model_validate(counter_mission()), registry)
    assert exc.value.location == "first"
    assert exc.value.code == "execution_failed"


def test_result_serialization_and_lineage(mission):
    registry = builtin_registry()
    result = run(mission, registry)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert result == run(mission, registry)
    assert result["schema_version"] == "1"
    assert result["mission_id"] == mission.id
    assert result["environment"]["distributions"]["PyYAML"] == version("PyYAML")
    canonical = json.dumps(mission.inputs["track"], sort_keys=True, separators=(",", ":")).encode()
    assert result["input_sha256"]["track"] == hashlib.sha256(canonical).hexdigest()
    for step in result["steps"].values():
        assert step["version"] == "0.0.1"
        assert step["assumptions"] and step["limitations"] and step["verification"]
    raw = mission.model_dump()
    raw["steps"]["elevation"]["parameters"]["minimum_elevation_deg"] = 80
    changed = run(Mission.model_validate(raw), registry)
    assert changed["mission_sha256"] != result["mission_sha256"]
    assert changed["input_sha256"] == result["input_sha256"]
    assert changed["steps"]["summary"]["output"]["visible_samples"] == 1


def test_sdk_revalidates_edited_bindings(mission):
    mission.steps["summary"].inputs["visibility"] = "typo"
    with pytest.raises(MissionError, match="visibility"):
        run(mission, builtin_registry())


def test_result_is_independent_of_later_mission_edits(mission):
    result = run(mission, builtin_registry())
    mission.steps["summary"].inputs["visibility"] = "steps.missing"
    assert result["steps"]["summary"]["bindings"] == {"visibility": "steps.elevation"}


def test_undeclared_input_consumer(mission):
    data = mission.model_dump()
    data["inputs"]["stats_typo"] = {"count": 1}
    with pytest.raises(MissionError, match="stats_typo") as exc:
        validate(Mission.model_validate(data), builtin_registry())
    assert exc.value.code == "unused_input"


def test_missing_plugin_distribution_fails_before_execution():
    registry = Registry()
    registry.register(replace(COUNTER, dependencies=("theatryx-absent-test-dependency",)))
    with pytest.raises(MissionError) as exc:
        run(Mission.model_validate(counter_mission()), registry)
    assert exc.value.code == "missing_distribution"
