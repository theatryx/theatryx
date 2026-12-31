# Engineering package interface 1

For opt-in Studio model registration, see [post-delivery interface 1](EXTENSIONS.md).

An engineering package is a Python callable paired with a `Capability` declaration. The declaration contains a unique identifier, exact model version, description, input and parameter classes, one output class, assumptions, limitations and verification references. Optional fields identify other installed runtime distributions and the package's SPDX license expression. An empty verification list means no evidence has been supplied. Both built-in packages declare `Apache-2.0`.

Subclass `Contract` for strict Pydantic models. Every named field on the input wrapper is a port with a concrete contract class. Use required fields, unit-qualified names, frame/time literals and value constraints to express physical meaning. Use JSON-representable data and stable serializations. Share the actual port class with consumers. Parameters can use `NoParameters`. Keep execution deterministic, side-effect free and independent of the current directory. Declare the distribution name for an independently installed plugin in `dependencies` so its installed version appears in provenance.

## Add a requirement check

After `theatryx init mission.yaml`, run the following in the same directory. It adds a third package that checks whether the synthetic study has at least two visible samples. The test suite executes this example.

```python
from theatryx import Capability, Contract, Mission, builtin_registry, load_mission, run
from theatryx.packages import SampleSummary
from pydantic import Field


class Inputs(Contract):
    summary: SampleSummary


class Requirement(Contract):
    required_visible_samples: int = Field(ge=0)


class Verdict(Contract):
    satisfied: bool


def check(inputs: Inputs, parameters: Requirement) -> Verdict:
    return Verdict(satisfied=inputs.summary.visible_samples >= parameters.required_visible_samples)


registry = builtin_registry()
registry.register(
    Capability(
        id="study.requirement",
        version="1",
        description="Evaluate a visible-sample count requirement.",
        inputs=Inputs,
        parameters=Requirement,
        output=Verdict,
        execute=check,
        assumptions=("The requirement applies to the supplied sample set.",),
        limitations=("The requirement measures an integer count.",),
        verification=("tests/test_package_example.py",),
    )
)
data = load_mission("mission.yaml").model_dump()
data["steps"]["requirement"] = {
    "package": "study.requirement",
    "version": "1",
    "inputs": {"summary": "steps.summary"},
    "parameters": {"required_visible_samples": 2},
}
result = run(Mission.model_validate(data), registry)
assert result["steps"]["requirement"]["output"] == {"satisfied": True}
```

To distribute a capability, put its models, declaration, callable and independent reference tests in an ordinary Python distribution. The host installs a reviewed build, imports its declaration and calls `registry.register(...)`. `registry.get(id).describe()` returns machine-readable schemas. Entry-point auto-discovery and remote installation are deferred until the host has an explicit selection and trust policy.
