"""Model 4 engineering primitives. All Cartesian inputs are metres in one frame."""

import math
from typing import Any

import numpy as np
from astropy.constants import R_sun

from ..packages import A_M, E2
from .execution import reuse
from .models import Interval, Optics
from .science import GM, Vector, grid

J2 = 1.08262668e-3
AXES = np.array([A_M, A_M, A_M * math.sqrt(1 - E2)])


def j2_rates(a: float, e: float, i: float) -> tuple[float, float, float]:
    """Mean node, argument of periapsis and anomaly rates, radians per second."""
    n = math.sqrt(GM / a**3)
    k = 0.75 * J2 * n * (A_M / (a * (1 - e**2))) ** 2
    c = math.cos(i)
    corrected = n + k * math.sqrt(1 - e**2) * (3 * c * c - 1)
    k *= corrected / n
    return -2 * k * c, k * (5 * c * c - 1), corrected


def norm(a: Vector) -> Vector:
    return np.asarray(np.linalg.norm(a, axis=1), dtype=float)


def dot(a: Vector, b: Vector) -> Vector:
    return np.asarray((a * b).sum(axis=1), dtype=float)


def unit(a: Vector) -> Vector:
    return np.asarray(a / np.maximum(norm(a), 1e-24)[:, None], dtype=float)


def projection(pos: Vector, look: Vector, across: Vector, camera: Optics) -> dict[str, Vector]:
    """Central pixel differential and full detector extents on the WGS 84 ellipsoid."""
    u = unit(look)
    side = unit(np.asarray(np.cross(u, across), dtype=float))
    x = np.asarray(np.cross(side, u), dtype=float)
    p = pos / AXES

    def intercept(d: Vector) -> tuple[Vector, Vector]:
        v = d / AXES
        b = dot(p, v)
        a = dot(v, v)
        disc = b * b - a * (dot(p, p) - 1)
        t = (-b - np.sqrt(np.maximum(disc, 0))) / np.maximum(a, 1e-30)
        valid = (disc > 0) & (t > 0) & (norm(side) > 0.9)
        return pos + t[:, None] * d, valid.astype(float)

    hit, valid = intercept(u)
    normal = unit(hit / (AXES**2))
    mu = -dot(u, normal)
    valid *= mu > 1e-8
    pitch = camera.pixel_um * 0.001 / camera.focal_mm
    result = {
        "ground_valid": valid,
        "incidence_deg": np.where(valid, np.degrees(np.arccos(np.clip(mu, 0, 1))), 0.0),
    }
    for key, axis, count in (("x", x, camera.width_px), ("y", side, camera.height_px)):
        slope = dot(axis, normal) / np.maximum(mu, 1e-8)
        result[f"ground_{key}_m"] = valid * norm(hit - pos) * pitch * np.hypot(1, slope)
        offset = axis * (pitch * count / 2)
        left, ok1 = intercept(u - offset)
        right, ok2 = intercept(u + offset)
        result[f"footprint_{key}_valid"] = valid * ok1 * ok2
        result[f"footprint_{key}_m"] = valid * ok1 * ok2 * norm(left - right)
    return result


def sunlight(pos: Vector, sun: Vector) -> Vector:
    """Visible solar disc fraction, using apparent Earth limb in the occultation plane."""
    view = unit(sun - pos)
    center = unit(-pos)
    sep = np.arccos(np.clip(dot(view, center), -1, 1))
    solar = np.arcsin(float(R_sun.value) / norm(sun - pos))
    side = unit(view - dot(view, center)[:, None] * center)
    # Tangency condition in scaled coordinates, expressed in tan(limb angle).
    p = pos / AXES
    c = center / AXES
    s = side / AXES
    k = dot(p, p) - 1
    a = dot(p, s) ** 2 - k * dot(s, s)
    b = dot(p, c) * dot(p, s) - k * dot(c, s)
    d = dot(p, c) ** 2 - k * dot(c, c)
    earth = np.arctan2(b + np.sqrt(np.maximum(0, b * b - a * d)), -a)
    earth = np.where(norm(side) < 0.5, np.arcsin(np.clip(A_M / norm(pos), 0, 1)), earth)
    # Circle overlap in the angular plane.
    z = np.maximum(sep, 1e-12)
    x = (z * z + solar**2 - earth**2) / (2 * z)

    def cap(radius: Vector, h: Vector) -> Vector:
        return np.asarray(
            radius**2 * np.arccos(np.clip(h / radius, -1, 1))
            - h * np.sqrt(np.maximum(0, radius**2 - h**2)),
            dtype=float,
        )

    overlap = cap(solar, x) + cap(earth, z - x)
    return np.asarray(
        np.where(
            sep >= earth + solar,
            1.0,
            np.where(sep <= earth - solar, 0.0, np.clip(1 - overlap / (np.pi * solar**2), 0, 1)),
        ),
        dtype=float,
    )


def solar_position(t: Vector, span: Interval) -> Vector:
    from .engineering import solar_vector

    return reuse(
        ("sun", span.start, t.dtype.str, t.tobytes()), t.size * 32, lambda: solar_vector(t, span)
    )


def light_profile(
    motion: Any, span: Interval, step: float = 20, tol: float = 0.01
) -> list[tuple[float, float, float]]:
    """Piecewise illumination. Split every detected shadow edge, integrate penumbra in substeps."""

    def lit(t: Vector) -> Vector:
        return sunlight(motion.pose(t).pos, solar_position(t, span))

    times = grid(span.seconds, step)
    values = lit(times)
    edges = [0.0, span.seconds]
    for level in (1e-8, 1 - 1e-8):
        flags = values > level
        ix = np.flatnonzero(flags[1:] != flags[:-1])
        if not len(ix):
            continue
        lo, hi = times[ix], times[ix + 1]
        while np.max(hi - lo) > tol:
            mid = (lo + hi) * 0.5
            same = (lit(mid) > level) == flags[ix]
            lo, hi = np.where(same, mid, lo), np.where(same, hi, mid)
        edges.extend(((lo + hi) * 0.5).tolist())
    bounds = np.unique(edges)
    midpoints = lit((bounds[:-1] + bounds[1:]) * 0.5)
    marks = [bounds[0]]
    for start, end, f in zip(bounds[:-1], bounds[1:], midpoints, strict=True):
        if 0 < f < 1:
            marks.extend(np.linspace(start, end, 17)[1:])
        else:
            marks.append(end)
    x = np.asarray(marks)
    return list(
        zip(x[:-1].tolist(), x[1:].tolist(), lit((x[1:] + x[:-1]) * 0.5).tolist(), strict=True)
    )


def transfer(
    rows: list[tuple[float, float, float]], start: float, end: float, mb: float
) -> tuple[float, float]:
    """Occupied seconds and delivered decimal MB for adjacent rate segments."""
    left = mb
    cursor = start
    for lo, hi, rate in rows:
        if hi <= cursor:
            continue
        if lo > cursor + 1e-6 or cursor >= end or rate <= 0:
            break
        duration = min(min(hi, end) - cursor, left * 8 / rate)
        left -= duration * rate / 8
        cursor += duration
        if left <= 1e-9:
            break
    return cursor - start, mb - left
