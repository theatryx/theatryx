"""Explicit capability identities for reduced retention with the same observation models."""

from dataclasses import replace
from functools import partial
from typing import Any

from .. import Registry
from ..contracts import Capability, Contract
from .science import OBSERVATION, PairOutput, observation
from .trajectories import OBSERVE, ExtendedOutput, observe


class PairSummary(PairOutput):
    sample_conflict: bool


class SourceSummary(ExtendedOutput):
    sample_conflict: bool


def register_summaries(registry: Registry, version: str) -> None:
    if version in {"3", "4"}:
        from .engineering import engineering_model
        from .engineering import observe as engineering_observe

        registry.register(
            replace(
                engineering_model(version),
                version=version,
                id=engineering_model(version).id + "_summary",
                execute=partial(engineering_observe, summary=True),
            )
        )
        return

    def register(cap: Capability[Any, Any, Any], output: type[Contract], fn: Any) -> None:
        def calculate(inputs: Any, params: Any) -> Contract:
            from . import sample_conflict

            result = fn(inputs, params, include_samples=version == "2").model_dump()
            conflict = sample_conflict(result, params.tolerance_s)
            return output(**{**result, "samples": [], "sample_conflict": conflict})

        registry.register(
            replace(
                cap,
                id=cap.id + "_summary",
                version=version,
                output=output,
                execute=calculate,
                assumptions=cap.assumptions
                + (
                    ("Search and sample times jointly bracket event transitions.",)
                    if version == "2"
                    else ()
                ),
            )
        )

    register(OBSERVATION, PairSummary, observation)
    register(OBSERVE, SourceSummary, observe)
