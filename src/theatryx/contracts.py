"""Version 1 of the trusted, in-process engineering package interface."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict

from .errors import MissionError


class Contract(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False, frozen=True)


class NoParameters(Contract):
    """This package has no adjustable parameters."""


Inputs = TypeVar("Inputs", bound=Contract)
Parameters = TypeVar("Parameters", bound=Contract)
Output = TypeVar("Output", bound=Contract)


@dataclass(frozen=True)
class Capability(Generic[Inputs, Parameters, Output]):
    id: str
    version: str
    description: str
    inputs: type[Inputs]
    parameters: type[Parameters]
    output: type[Output]
    execute: Callable[[Inputs, Parameters], Output]
    assumptions: tuple[str, ...]
    limitations: tuple[str, ...]
    verification: tuple[str, ...]
    # Additional installed distributions used at runtime by an extension.
    dependencies: tuple[str, ...] = ()
    license_expression: str | None = None

    def ports(self) -> dict[str, type[Contract]]:
        ports = {}
        for name, field in self.inputs.model_fields.items():
            model = field.annotation
            if not isinstance(model, type) or not issubclass(model, Contract):
                raise MissionError(
                    "package_contract", f"Port {name} must declare a Contract", self.id
                )
            ports[name] = model
        return ports

    def describe(self) -> dict[str, Any]:
        return {
            "interface_version": "1",
            "id": self.id,
            "version": self.version,
            "description": self.description,
            "inputs": self.inputs.model_json_schema(),
            "parameters": self.parameters.model_json_schema(),
            "output": self.output.model_json_schema(),
            "assumptions": self.assumptions,
            "limitations": self.limitations,
            "verification": self.verification,
            "dependencies": self.dependencies,
            "license_expression": self.license_expression,
        }


class Registry:
    def __init__(self) -> None:
        self._packages: dict[str, Capability[Any, Any, Any]] = {}

    def register(self, package: Capability[Any, Any, Any]) -> None:
        if package.id in self._packages:
            raise MissionError(
                "duplicate_package", "Package identifier already registered", package.id
            )
        package.ports()
        self._packages[package.id] = package

    def list(self) -> list[str]:
        return sorted(self._packages)

    def get(self, package_id: str, version: str | None = None) -> Capability[Any, Any, Any]:
        if package_id not in self._packages:
            raise MissionError("unknown_package", "Package is not registered", package_id)
        package = self._packages[package_id]
        if version is not None and package.version != version:
            raise MissionError(
                "version_mismatch", f"Requested {version}, installed {package.version}", package_id
            )
        return package
