"""Local WGS 84 routes, with explicit piecewise-linear motion and checked polygons."""

import math
import random
from datetime import datetime, timedelta
from typing import Any

from ..packages import A_M
from .models import PlatformProfile, Waypoint


def wrap(x: float) -> float:
    return (x + 180) % 360 - 180


def time_delta(a: str, b: str) -> float:
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()


def validate_route(p: PlatformProfile) -> None:
    if len(p.route) < 2:
        raise ValueError("Supply at least two waypoints")
    if p.region:
        first = p.route[0].longitude_deg
        points = [(wrap(w.longitude_deg - first), w.latitude_deg) for w in p.route]
        for key, vertices in p.region.model_dump().items():
            if not vertices:
                continue
            poly = [(wrap(lon - first), lat) for lat, lon in vertices]
            if len(poly) < 3 or any(abs(x) > 90 or abs(y) >= 90 for x, y in poly):
                raise ValueError("Draw a local polygon with at least three vertices")
            edges = list(zip(poly, poly[1:] + poly[:1], strict=True))
            if any(
                a == b
                or any(
                    intersects(a, b, c, d)
                    for j, (c, d) in enumerate(edges)
                    if i + 1 < j and not (i == 0 and j == len(poly) - 1)
                )
                for i, (a, b) in enumerate(edges)
            ):
                raise ValueError("Draw a simple polygon without repeated or intersecting edges")
            if inside(points[0], poly) != (key != "exclusion") or any(
                intersects(x, y, u, v)
                for x, y in zip(points, points[1:], strict=False)
                for u, v in edges
            ):
                raise ValueError(f"Route touches or violates {key} boundary")
    previous = None
    for a, b in zip(p.route, p.route[1:], strict=False):
        dt = time_delta(a.time, b.time)
        dx = wrap(b.longitude_deg - a.longitude_deg)
        dy = b.latitude_deg - a.latitude_deg
        if dt <= 0 or max(abs(dx), abs(dy)) > 5:
            raise ValueError(
                "Use increasing UTC waypoints and local segments of at most 5 degrees per coordinate"
            )
        dx *= math.cos(math.radians((b.latitude_deg + a.latitude_deg) / 2))
        speed = A_M * math.radians(math.hypot(dx, dy)) / dt
        if p.max_speed_mps and speed > p.max_speed_mps:
            raise ValueError("Segment exceeds horizontal speed limit")
        if p.max_climb_mps and abs(b.height_m - a.height_m) / dt > p.max_climb_mps:
            raise ValueError("Segment exceeds climb or descent limit")
        heading = math.degrees(math.atan2(dx, dy))
        if (
            previous
            and speed
            and p.max_turn_deg_s
            and abs(wrap(heading - previous[0])) > p.max_turn_deg_s * min(dt, previous[1])
        ):
            raise ValueError("Turn exceeds waypoint heading-change limit")
        previous = (heading, dt) if speed else None


Point = tuple[float, float]


def inside(pt: Point, poly: list[Point]) -> bool:
    x, y = pt
    hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < x1 + (x2 - x1) * (y - y1) / (y2 - y1):
            hit = not hit
    return hit


def intersects(a: Point, b: Point, c: Point, d: Point) -> bool:
    def side(x: Point, y: Point, z: Point) -> float:
        return (y[0] - x[0]) * (z[1] - x[1]) - (y[1] - x[1]) * (z[0] - x[0])

    if any(max(a[i], b[i]) < min(c[i], d[i]) or max(c[i], d[i]) < min(a[i], b[i]) for i in (0, 1)):
        return False
    return side(a, b, c) * side(a, b, d) <= 0 and side(c, d, a) * side(c, d, b) <= 0


def generate_route(spec: dict[str, Any]) -> PlatformProfile:
    """Sample bounded perturbations of a timed start/end track. Reject boundary contact."""
    a, b = Waypoint.model_validate(spec["start"]), Waypoint.model_validate(spec["end"])
    n = int(spec.get("segments", 4))
    spread = float(spec.get("spread_deg", 0))
    if not 1 <= n <= 100 or not 0 <= spread <= 5:
        raise ValueError("Use 1–100 segments and 0–5 degrees spread")
    rng = random.Random(int(spec["seed"]))

    def point(lat: float, lon: float) -> Point:
        return (wrap(lon - a.longitude_deg), lat)

    areas = []
    for key in ("allowed", "corridor", "exclusion"):
        if spec.get(key):
            poly = [point(lat, lon) for lat, lon in spec[key]]
            if not 3 <= len(poly) <= 100 or any(abs(x) > 90 or abs(y) >= 90 for x, y in poly):
                raise ValueError("Draw a local polygon with 3–100 vertices")
            areas.append((poly, key != "exclusion"))
    seconds = time_delta(a.time, b.time)
    start = datetime.fromisoformat(a.time)
    reason = "route leaves the permitted area or touches a boundary"
    for _ in range(100 if spread else 1):
        route = [a]
        for i in range(1, n):
            t = i / n
            route.append(
                Waypoint(
                    time=(start + timedelta(seconds=t * seconds))
                    .isoformat()
                    .replace("+00:00", "Z"),
                    latitude_deg=a.latitude_deg
                    + (b.latitude_deg - a.latitude_deg) * t
                    + rng.uniform(-spread, spread),
                    longitude_deg=wrap(
                        a.longitude_deg
                        + wrap(b.longitude_deg - a.longitude_deg) * t
                        + rng.uniform(-spread, spread)
                    ),
                    height_m=a.height_m + (b.height_m - a.height_m) * t,
                )
            )
        route.append(b)
        points = [point(w.latitude_deg, w.longitude_deg) for w in route]
        if any(
            inside(points[0], poly) != allowed
            or any(
                intersects(x, y, u, v)
                for x, y in zip(points, points[1:], strict=False)
                for u, v in zip(poly, poly[1:] + poly[:1], strict=True)
            )
            for poly, allowed in areas
        ):
            continue
        try:
            return PlatformProfile.model_validate(
                {
                    **spec["limits"],
                    "route": route,
                    "region": {k: spec.get(k, []) for k in ("allowed", "exclusion", "corridor")},
                }
            )
        except ValueError as exc:
            reason = str(exc)
    raise ValueError("No feasible generated route. Check endpoints, limits and spread. " + reason)
