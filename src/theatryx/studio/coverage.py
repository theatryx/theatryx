"""Count the time covered by at least one selected sensor for each target."""

from datetime import datetime

from ..contracts import Capability, Contract, NoParameters
from ..mission import Name
from .models import Interval


class TargetWindows(Contract):
    targets: dict[Name, list[Interval] | None]


class CoverageInputs(Contract):
    interval: Interval
    windows: TargetWindows


class Coverage(Contract):
    covered: list[Interval]
    gaps: list[Interval]
    covered_seconds: float
    percent: float
    longest_gap_seconds: float


class CoverageResult(Contract):
    targets: dict[Name, Coverage | None]


def ranges(interval: Interval, windows: list[Interval]) -> Coverage:
    start, end = map(datetime.fromisoformat, (interval.start, interval.end))
    spans: list[tuple[datetime, datetime]] = []
    for window in windows:
        left = max(start, datetime.fromisoformat(window.start))
        right = min(end, datetime.fromisoformat(window.end))
        if left < right:
            spans.append((left, right))
    coverage: list[Interval] = []
    gaps: list[Interval] = []

    def span(a: datetime, b: datetime) -> Interval:
        return Interval(
            start=a.isoformat().replace("+00:00", "Z"), end=b.isoformat().replace("+00:00", "Z")
        )

    cursor = start
    for a, b in sorted(spans):
        if a > cursor:
            gaps.append(span(cursor, a))
        if b <= cursor:
            continue
        if coverage and a <= cursor:
            coverage[-1] = Interval(start=coverage[-1].start, end=span(a, b).end)
        else:
            coverage.append(span(a, b))
        cursor = b
    if cursor < end:
        gaps.append(span(cursor, end))
    total = sum(w.seconds for w in coverage)
    return Coverage(
        covered=coverage,
        gaps=gaps,
        covered_seconds=total,
        percent=100 * total / interval.seconds,
        longest_gap_seconds=max((w.seconds for w in gaps), default=0),
    )


def summarize(inputs: CoverageInputs, _: NoParameters) -> CoverageResult:
    return CoverageResult(
        targets={
            k: None if windows is None else ranges(inputs.interval, windows)
            for k, windows in inputs.windows.targets.items()
        }
    )


COVERAGE = Capability(
    "studio.target_coverage",
    "1",
    "Union of observation intervals by target",
    CoverageInputs,
    NoParameters,
    CoverageResult,
    summarize,
    ("UTC interval duration in seconds. All selected pairs share the reported analysis interval.",),
    (
        "Geometric opportunities only. A null target has no evaluated pair. Event-search error carries through to coverage.",
    ),
    ("tests/test_studio_import_release.py",),
    license_expression="Apache-2.0",
)
