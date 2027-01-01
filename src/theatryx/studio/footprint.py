"""Display-only WGS 84 intersection of an instantaneous satellite field of view."""

from typing import Annotated, Literal

import numpy as np
from pydantic import Field

from ..contracts import Capability, Contract, NoParameters
from ..packages import A_M, FLATTENING
from .science import Vector

XYZ = Annotated[list[float], Field(min_length=3, max_length=3)]


class View(Contract):
    origin_m: XYZ
    boresight: XYZ
    horizontal: XYZ
    vertical: XYZ
    shape: Literal["cone", "rectangle"]
    horizontal_deg: float = Field(gt=0, le=90)
    vertical_deg: float = Field(gt=0, le=90)


class ViewInputs(Contract):
    view: View


class Outline(Contract):
    frame: Literal["ITRS"]
    unit: Literal["m"]
    segments: list[list[list[float]]]


def arcs(points: Vector, mask: Vector) -> list[list[list[float]]]:
    # Break polylines wherever a boundary leaves the visible ellipsoid.
    return [
        points[group].tolist()
        for group in np.split(np.arange(len(mask)), np.flatnonzero(mask[1:] != mask[:-1]) + 1)
        if len(group) > 1 and mask[group[0]]
    ]


def footprint(inputs: ViewInputs, _: NoParameters) -> Outline:
    v = inputs.view
    axis, x, y = np.array([v.boresight, v.horizontal, v.vertical])
    basis = np.array([axis, x, y])
    if not np.allclose(basis @ basis.T, np.eye(3), rtol=0, atol=1e-5):
        raise ValueError("Footprint requires orthogonal unit axes")
    axes = np.array([A_M, A_M, A_M * (1 - FLATTENING)])
    origin = np.array(v.origin_m)
    o = origin / axes
    distance = np.linalg.norm(o)
    if distance <= 1:
        raise ValueError("Select an observer outside the WGS 84 ellipsoid")
    sweep = np.linspace(0, 2 * np.pi, 361)
    angles = np.radians([v.horizontal_deg, v.vertical_deg])
    c, s = np.cos(sweep)[:, None], np.sin(sweep)[:, None]
    if v.shape == "cone":
        rays = axis * np.cos(angles[0]) + (c * x + s * y) * np.sin(angles[0])
    else:
        if max(angles) >= np.pi / 2:
            raise ValueError("Rectangular half-angles must be below 90 degrees")
        rays = np.asarray(
            axis
            + (c * x * np.tan(angles[0]) + s * y * np.tan(angles[1])) / np.maximum(abs(c), abs(s)),
            dtype=float,
        )
    d = rays / axes
    a = np.sum(d * d, axis=1)
    b = d @ o
    disc = b * b - a * (distance**2 - 1)
    roots = (-b - np.sqrt(np.maximum(0, disc))) / a
    segments = arcs(origin + rays * roots[:, None], (disc >= 0) & (roots >= 0))
    n = o / distance
    u = np.cross(n, np.eye(3)[np.argmin(abs(n))])
    u /= np.linalg.norm(u)
    limb = (n / distance + (c * u + s * np.cross(n, u)) * np.sqrt(1 - 1 / distance**2)) * axes
    ray = limb - origin
    z = ray @ axis
    if v.shape == "cone":
        inside = z >= np.linalg.norm(ray, axis=1) * np.cos(angles[0])
    else:
        inside = (
            (z > 0)
            & (abs(ray @ x) <= z * np.tan(angles[0]))
            & (abs(ray @ y) <= z * np.tan(angles[1]))
        )
    segments.extend(arcs(limb, inside))
    return Outline(frame="ITRS", unit="m", segments=segments)


FOOTPRINT = Capability(
    "studio.footprint",
    "1",
    "Instantaneous WGS 84 footprint boundary",
    ViewInputs,
    NoParameters,
    Outline,
    footprint,
    (
        "Ray intersection and apparent limb on the WGS 84 reference ellipsoid. ITRS metres and sensor-frame unit vectors.",
    ),
    (
        "Display geometry sampled at one-degree boundary increments. Narrow grazing arcs can fall between displayed vertices. Terrain and facility masks omitted.",
    ),
    ("tests/test_studio_import_release.py",),
    dependencies=("numpy",),
    license_expression="Apache-2.0",
)
