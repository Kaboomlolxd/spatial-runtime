from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .geometry import Point, resample_polyline
from .primitives import Path, Polygon, Polyline

Boundary = Path | Polyline | Iterable[Point | tuple[float, float]]


class Surface(Polygon):
    """A Coons-style parametric surface bounded by four curves."""

    def __init__(
        self,
        *,
        top: Boundary,
        left: Boundary,
        right: Boundary,
        bottom: Boundary,
        id: str,
        samples: int = 32,
        **kwargs: Any,
    ) -> None:
        self.top_boundary = _sample(top, samples)
        self.left_boundary = _sample(left, samples)
        self.right_boundary = _sample(right, samples)
        self.bottom_boundary = _sample(bottom, samples)
        outline = (
            self.top_boundary
            + self.right_boundary[1:]
            + list(reversed(self.bottom_boundary[:-1]))
            + list(reversed(self.left_boundary[1:-1]))
        )
        super().__init__(outline, id=id, **kwargs)
        self.metadata["geometry_kind"] = "surface"

    @classmethod
    def from_boundaries(
        cls,
        *,
        top: Boundary,
        left: Boundary,
        right: Boundary,
        bottom: Boundary,
        id: str = "surface",
        **kwargs: Any,
    ) -> Surface:
        return cls(
            top=top,
            left=left,
            right=right,
            bottom=bottom,
            id=id,
            **kwargs,
        )

    def point(self, u: float, v: float) -> Point:
        u = max(0, min(1, u))
        v = max(0, min(1, v))
        top = _point(self.top_boundary, u)
        bottom = _point(self.bottom_boundary, u)
        left = _point(self.left_boundary, v)
        right = _point(self.right_boundary, v)
        p00 = self.top_boundary[0]
        p10 = self.top_boundary[-1]
        p01 = self.bottom_boundary[0]
        p11 = self.bottom_boundary[-1]
        bilinear = (
            p00 * ((1 - u) * (1 - v))
            + p10 * (u * (1 - v))
            + p01 * ((1 - u) * v)
            + p11 * (u * v)
        )
        return top * (1 - v) + bottom * v + left * (1 - u) + right * u - bilinear

    def flow(self, u: float, v: float) -> Point:
        epsilon = 1e-4
        return (
            self.point(min(1, u + epsilon), v) - self.point(max(0, u - epsilon), v)
        ).normalized()

    def normal(self, u: float, v: float) -> Point:
        return self.flow(u, v).perpendicular()

    def grid(self, columns: int, rows: int) -> list[list[Point]]:
        return [
            [
                self.point(
                    column / max(columns - 1, 1),
                    row / max(rows - 1, 1),
                )
                for column in range(columns)
            ]
            for row in range(rows)
        ]

    def _translate_geometry(self, dx: float, dy: float) -> None:
        super()._translate_geometry(dx, dy)
        delta = Point(dx, dy)
        self._map_boundaries(lambda point: point + delta)

    def _scale_geometry(self, sx: float, sy: float, pivot: Point) -> None:
        super()._scale_geometry(sx, sy, pivot)
        self._map_boundaries(
            lambda point: Point(
                pivot.x + (point.x - pivot.x) * sx,
                pivot.y + (point.y - pivot.y) * sy,
            )
        )

    def _rotate_geometry(self, degrees: float, pivot: Point) -> None:
        super()._rotate_geometry(degrees, pivot)
        self._map_boundaries(lambda point: point.rotated(degrees, pivot))

    def _map_boundaries(self, transform: Any) -> None:
        self.top_boundary = [transform(point) for point in self.top_boundary]
        self.left_boundary = [transform(point) for point in self.left_boundary]
        self.right_boundary = [transform(point) for point in self.right_boundary]
        self.bottom_boundary = [transform(point) for point in self.bottom_boundary]

    def geometry_dict(self) -> dict[str, Any]:
        data = super().geometry_dict()
        data["boundaries"] = {
            "top": [point.as_tuple() for point in self.top_boundary],
            "left": [point.as_tuple() for point in self.left_boundary],
            "right": [point.as_tuple() for point in self.right_boundary],
            "bottom": [point.as_tuple() for point in self.bottom_boundary],
        }
        return data


def _sample(boundary: Boundary, count: int) -> list[Point]:
    if isinstance(boundary, Path):
        return [boundary.point_at(index / max(count - 1, 1)) for index in range(count)]
    if isinstance(boundary, Polyline):
        return resample_polyline(boundary.points, count)
    return resample_polyline([Point.coerce(point) for point in boundary], count)


def _point(points: list[Point], amount: float) -> Point:
    position = amount * (len(points) - 1)
    before = int(position)
    after = min(before + 1, len(points) - 1)
    return points[before].lerp(points[after], position - before)
