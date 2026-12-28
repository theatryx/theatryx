"""Theatryx local mission engineering SDK."""

from importlib.metadata import version

from .contracts import Capability, Contract, NoParameters, Registry
from .engine import run, validate
from .errors import MissionError
from .mission import Mission, load_mission
from .packages import builtin_registry

__version__ = version("theatryx")
__all__ = [
    "Capability",
    "Contract",
    "Mission",
    "MissionError",
    "NoParameters",
    "Registry",
    "__version__",
    "builtin_registry",
    "load_mission",
    "run",
    "validate",
]
