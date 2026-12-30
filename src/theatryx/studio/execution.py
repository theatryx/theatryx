"""Short-lived, bounded scratch data and cooperative cancellation for Studio runs."""

from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Literal, TypeVar, cast

from ..errors import MissionError


class Cancelled(ValueError):
    """Stop the entire calculation, including its parent campaign."""


Detail = Literal["full", "summary"]
Progress = Callable[[dict[str, Any]], None]
Cancel = Callable[[], bool]
T = TypeVar("T")
BLOCK = 8192
CACHE_BYTES = 96 * 1024**2
WORK_LIMIT = {"full": 250_000, "summary": 3_000_000}
STUDY_LIMIT = 6_000_000


def never() -> bool:
    return False


def silent(update: dict[str, Any]) -> None:
    pass


def validate_detail(detail: Detail) -> None:
    if detail not in WORK_LIMIT:
        raise ValueError("Choose full or summary detail")


@dataclass
class Execution:
    cancel: Cancel
    progress: Progress
    pairs: int
    done: int = 0
    used: int = 0
    cache: OrderedDict[tuple[Any, ...], tuple[Any, int]] = field(default_factory=OrderedDict)


_active: ContextVar[Execution | None] = ContextVar("studio_execution", default=None)


@contextmanager
def execution(cancel: Cancel, progress: Progress, pairs: int) -> Iterator[None]:
    token = _active.set(Execution(cancel, progress, pairs))
    try:
        yield
    except MissionError as exc:
        if isinstance(exc.__cause__, Cancelled):
            raise Cancelled("Study cancelled") from exc
        raise
    finally:
        _active.reset(token)


def checkpoint(*, pair: bool = False) -> None:
    job = _active.get()
    if job:
        if pair:
            job.progress(dict(phase="Geometry", completed=job.done, total=job.pairs))
            job.done += 1
        if job.cancel():
            raise Cancelled("Study cancelled")


def reuse(key: tuple[Any, ...], size: int, compute: Callable[[], T]) -> T:
    """Exact, analysis-local identity. Only immutable inputs or read-only results are shared."""
    job = _active.get()
    if not job or size > CACHE_BYTES:
        return compute()
    if key in job.cache:
        value, weight = job.cache.pop(key)
    else:
        value = compute()
        weight = size + 512
        while job.cache and (job.used + weight > CACHE_BYTES or len(job.cache) >= 512):
            job.used -= job.cache.popitem(last=False)[1][1]
        job.used += weight
    job.cache[key] = (value, weight)
    return cast(T, value)
