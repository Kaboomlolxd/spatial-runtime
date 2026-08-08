from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from .geometry import Point, convex_hull
from .node import Node
from .primitives import Path, Polygon, Polyline, as_polygon
from .skeleton import Skeleton

WidthProfile = float | list[float] | Callable[[float], float]


class Ribbon(Polygon):
    def __init__(
        self,
        spine: Path | Polyline | Iterable[Point | tuple[float, float]],
        width: WidthProfile,
        *,
        id: str = "ribbon",
        samples: int = 64,
        **kwargs: Any,
    ) -> None:
        points = _spine_points(spine, samples)
        left: list[Point] = []
        right: list[Point] = []
        for index, point in enumerate(points):
            t = index / max(len(points) - 1, 1)
            tangent = _tangent(points, index)
            normal = tangent.perpendicular().normalized()
            half_width = _width(width, t) / 2
            left.append(point + normal * half_width)
            right.append(point - normal * half_width)
        super().__init__(left + list(reversed(right)), id=id, **kwargs)
        self.metadata["derived_from"] = getattr(spine, "full_id", "points")
        self.metadata["geometry_kind"] = "ribbon"


class Tube(Ribbon):
    def __init__(
        self,
        spine: Skeleton | Path | Polyline | Iterable[Point | tuple[float, float]],
        width_profile: WidthProfile,
        *,
        id: str = "tube",
        chain: Iterable[str] | None = None,
        **kwargs: Any,
    ) -> None:
        if isinstance(spine, Skeleton):
            names = list(chain or spine.joints.keys())
            resolved: Path | Polyline | Iterable[Point | tuple[float, float]] = (
                spine.chain(*names)
            )
        else:
            resolved = spine
        super().__init__(resolved, width_profile, id=id, **kwargs)
        self.metadata["geometry_kind"] = "tube"

    @classmethod
    def around(
        cls,
        spine: Skeleton | Path | Polyline | Iterable[Point | tuple[float, float]],
        *,
        width_profile: WidthProfile,
        id: str = "tube",
        chain: Iterable[str] | None = None,
        **kwargs: Any,
    ) -> Tube:
        return cls(
            spine,
            width_profile,
            id=id,
            chain=chain,
            **kwargs,
        )


class Envelope(Polygon):
    @classmethod
    def around(
        cls,
        objects: Iterable[Node],
        *,
        id: str = "envelope",
        padding: float = 0,
        **kwargs: object,
    ) -> Envelope:
        points = []
        for node in objects:
            bounds = node.bounds.expand(padding)
            points.extend(
                [
                    Point(bounds.left, bounds.top),
                    Point(bounds.right, bounds.top),
                    Point(bounds.right, bounds.bottom),
                    Point(bounds.left, bounds.bottom),
                ]
            )
        return cls(convex_hull(points), id=id, **kwargs)


class Hull(Polygon):
    @classmethod
    def around(
        cls,
        objects: Iterable[Node],
        *,
        id: str = "hull",
        **kwargs: object,
    ) -> Hull:
        points = [point for node in objects for point in as_polygon(node)]
        return cls(convex_hull(points), id=id, **kwargs)


class StrokeRegion(Ribbon):
    pass


def _spine_points(
    spine: Path | Polyline | Iterable[Point | tuple[float, float]],
    samples: int,
) -> list[Point]:
    if isinstance(spine, Path):
        return [spine.point_at(index / max(samples - 1, 1)) for index in range(samples)]
    if isinstance(spine, Polyline):
        return [spine.point_at(index / max(samples - 1, 1)) for index in range(samples)]
    return [Point.coerce(point) for point in spine]


def _tangent(points: list[Point], index: int) -> Point:
    before = points[max(0, index - 1)]
    after = points[min(len(points) - 1, index + 1)]
    return (after - before).normalized()


def _width(profile: WidthProfile, t: float) -> float:
    if callable(profile):
        return float(profile(t))
    if isinstance(profile, list):
        if not profile:
            return 0
        position = t * (len(profile) - 1)
        before = int(position)
        after = min(before + 1, len(profile) - 1)
        amount = position - before
        return profile[before] + (profile[after] - profile[before]) * amount
    return float(profile)
