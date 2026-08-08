from __future__ import annotations

from collections.abc import Iterable
from functools import partial
from math import cos, hypot, radians, sin
from typing import Any

from .geometry import (
    Bounds,
    Direction,
    Point,
    cubic_point,
    pairwise,
    point_in_polygon,
    polygon_area,
    polygon_centroid,
    quadratic_point,
    resample_polyline,
)
from .node import Handle, Node


class Circle(Node):
    def __init__(
        self,
        center: Point | tuple[float, float],
        radius: float,
        *,
        id: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(id=id, **kwargs)
        self.center_point = Point.coerce(center)
        if radius <= 0:
            raise ValueError("Circle radius must be positive")
        self.radius = float(radius)

    @property
    def bounds(self) -> Bounds:
        return Bounds(
            self.center_point.x - self.radius,
            self.center_point.y - self.radius,
            self.center_point.x + self.radius,
            self.center_point.y + self.radius,
        )

    def _translate_geometry(self, dx: float, dy: float) -> None:
        self.center_point = self.center_point + Point(dx, dy)

    def _scale_geometry(self, sx: float, sy: float, pivot: Point) -> None:
        self.center_point = Point(
            pivot.x + (self.center_point.x - pivot.x) * sx,
            pivot.y + (self.center_point.y - pivot.y) * sy,
        )
        self.radius *= (abs(sx) + abs(sy)) / 2

    def _rotate_geometry(self, degrees: float, pivot: Point) -> None:
        self.center_point = self.center_point.rotated(degrees, pivot)

    def _semantic_handles(self) -> dict[str, Handle]:
        return {
            "center": Handle(
                "center", "point", self.center_point, lambda value: self.move_to(value)
            ),
            "radius": Handle(
                "radius",
                "scalar",
                self.radius,
                lambda value: setattr(self, "radius", max(float(value), 1e-9)),
            ),
        }

    def to_polygon(self, resolution: int = 48) -> list[Point]:
        return [
            Point(
                self.center_point.x
                + cos(2 * 3.141592653589793 * i / resolution) * self.radius,
                self.center_point.y
                + sin(2 * 3.141592653589793 * i / resolution) * self.radius,
            )
            for i in range(resolution)
        ]

    def geometry_dict(self) -> dict[str, Any]:
        return {"center": self.center_point.as_tuple(), "radius": self.radius}


class Ellipse(Node):
    def __init__(
        self,
        center: Point | tuple[float, float],
        rx: float,
        ry: float,
        *,
        id: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(id=id, **kwargs)
        self.center_point = Point.coerce(center)
        if rx <= 0 or ry <= 0:
            raise ValueError("Ellipse radii must be positive")
        self.rx = float(rx)
        self.ry = float(ry)

    @property
    def bounds(self) -> Bounds:
        return Bounds(
            self.center_point.x - self.rx,
            self.center_point.y - self.ry,
            self.center_point.x + self.rx,
            self.center_point.y + self.ry,
        )

    def _translate_geometry(self, dx: float, dy: float) -> None:
        self.center_point = self.center_point + Point(dx, dy)

    def _scale_geometry(self, sx: float, sy: float, pivot: Point) -> None:
        self.center_point = Point(
            pivot.x + (self.center_point.x - pivot.x) * sx,
            pivot.y + (self.center_point.y - pivot.y) * sy,
        )
        self.rx *= abs(sx)
        self.ry *= abs(sy)

    def _rotate_geometry(self, degrees: float, pivot: Point) -> None:
        self.center_point = self.center_point.rotated(degrees, pivot)
        self.rotation = getattr(self, "rotation", 0.0) + degrees

    def _semantic_handles(self) -> dict[str, Handle]:
        return {
            "center": Handle(
                "center", "point", self.center_point, lambda value: self.move_to(value)
            ),
            "width": Handle(
                "width",
                "scalar",
                self.rx * 2,
                lambda value: setattr(self, "rx", max(float(value) / 2, 1e-9)),
            ),
            "height": Handle(
                "height",
                "scalar",
                self.ry * 2,
                lambda value: setattr(self, "ry", max(float(value) / 2, 1e-9)),
            ),
        }

    def to_polygon(self, resolution: int = 48) -> list[Point]:
        rotation = radians(getattr(self, "rotation", 0.0))
        points = []
        for index in range(resolution):
            angle = 2 * 3.141592653589793 * index / resolution
            local = Point(cos(angle) * self.rx, sin(angle) * self.ry)
            points.append(
                Point(
                    self.center_point.x
                    + local.x * cos(rotation)
                    - local.y * sin(rotation),
                    self.center_point.y
                    + local.x * sin(rotation)
                    + local.y * cos(rotation),
                )
            )
        return points

    def geometry_dict(self) -> dict[str, Any]:
        return {
            "center": self.center_point.as_tuple(),
            "rx": self.rx,
            "ry": self.ry,
            "rotation": getattr(self, "rotation", 0.0),
        }


class Rect(Node):
    def __init__(
        self,
        x: float,
        y: float,
        width: float,
        height: float,
        *,
        id: str,
        radius: float = 0,
        **kwargs: Any,
    ) -> None:
        super().__init__(id=id, **kwargs)
        if width <= 0 or height <= 0:
            raise ValueError("Rect width and height must be positive")
        self.x = float(x)
        self.y = float(y)
        self.width = float(width)
        self.height = float(height)
        self.radius = float(radius)
        self.rotation = 0.0

    @property
    def bounds(self) -> Bounds:
        return Bounds.around(self.to_polygon())

    def _translate_geometry(self, dx: float, dy: float) -> None:
        self.x += dx
        self.y += dy

    def _scale_geometry(self, sx: float, sy: float, pivot: Point) -> None:
        top_left = Point(
            pivot.x + (self.x - pivot.x) * sx,
            pivot.y + (self.y - pivot.y) * sy,
        )
        self.x = top_left.x
        self.y = top_left.y
        self.width *= abs(sx)
        self.height *= abs(sy)

    def _rotate_geometry(self, degrees: float, pivot: Point) -> None:
        center = Point(self.x + self.width / 2, self.y + self.height / 2)
        rotated = center.rotated(degrees, pivot)
        self.x = rotated.x - self.width / 2
        self.y = rotated.y - self.height / 2
        self.rotation += degrees

    def _semantic_handles(self) -> dict[str, Handle]:
        return {
            "center": Handle(
                "center", "point", self.center, lambda value: self.move_to(value)
            ),
            "width": Handle(
                "width",
                "scalar",
                self.width,
                lambda value: setattr(self, "width", max(float(value), 1e-9)),
            ),
            "height": Handle(
                "height",
                "scalar",
                self.height,
                lambda value: setattr(self, "height", max(float(value), 1e-9)),
            ),
            "corner_radius": Handle(
                "corner_radius",
                "scalar",
                self.radius,
                lambda value: setattr(self, "radius", max(float(value), 0.0)),
            ),
        }

    def to_polygon(self, resolution: int = 4) -> list[Point]:
        corners = [
            Point(self.x, self.y),
            Point(self.x + self.width, self.y),
            Point(self.x + self.width, self.y + self.height),
            Point(self.x, self.y + self.height),
        ]
        center = Point(self.x + self.width / 2, self.y + self.height / 2)
        return [point.rotated(self.rotation, center) for point in corners]

    def geometry_dict(self) -> dict[str, Any]:
        return {
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "radius": self.radius,
            "rotation": self.rotation,
        }


class Line(Node):
    def __init__(
        self,
        start: Point | tuple[float, float],
        end: Point | tuple[float, float],
        *,
        id: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(id=id, **kwargs)
        self.start = Point.coerce(start)
        self.end = Point.coerce(end)

    @classmethod
    def vertical(
        cls,
        x: float,
        y1: float,
        y2: float,
        *,
        id: str,
        **kwargs: Any,
    ) -> Line:
        return cls((x, y1), (x, y2), id=id, **kwargs)

    @classmethod
    def horizontal(
        cls,
        y: float,
        x1: float,
        x2: float,
        *,
        id: str,
        **kwargs: Any,
    ) -> Line:
        return cls((x1, y), (x2, y), id=id, **kwargs)

    @property
    def bounds(self) -> Bounds:
        return Bounds.around((self.start, self.end))

    def _translate_geometry(self, dx: float, dy: float) -> None:
        delta = Point(dx, dy)
        self.start = self.start + delta
        self.end = self.end + delta

    def _scale_geometry(self, sx: float, sy: float, pivot: Point) -> None:
        self.start = Point(
            pivot.x + (self.start.x - pivot.x) * sx,
            pivot.y + (self.start.y - pivot.y) * sy,
        )
        self.end = Point(
            pivot.x + (self.end.x - pivot.x) * sx,
            pivot.y + (self.end.y - pivot.y) * sy,
        )

    def _rotate_geometry(self, degrees: float, pivot: Point) -> None:
        self.start = self.start.rotated(degrees, pivot)
        self.end = self.end.rotated(degrees, pivot)

    def _semantic_handles(self) -> dict[str, Handle]:
        return {
            "start": Handle(
                "start",
                "point",
                self.start,
                lambda value: setattr(self, "start", Point.coerce(value)),
            ),
            "end": Handle(
                "end",
                "point",
                self.end,
                lambda value: setattr(self, "end", Point.coerce(value)),
            ),
        }

    def to_polygon(self, resolution: int = 2) -> list[Point]:
        return [self.start, self.end]

    def geometry_dict(self) -> dict[str, Any]:
        return {"start": self.start.as_tuple(), "end": self.end.as_tuple()}


class Path(Node):
    """A mutable SVG-like path with relative semantic construction helpers."""

    def __init__(
        self,
        start: Point | tuple[float, float],
        *,
        id: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(id=id, **kwargs)
        start_point = Point.coerce(start)
        self.commands: list[tuple[str, tuple[Point, ...]]] = [("M", (start_point,))]
        self._current = start_point

    def move_cursor_to(self, point: Point | tuple[float, float]) -> Path:
        """Start a new path subpath without transforming existing geometry."""

        self._current = Point.coerce(point)
        self.commands.append(("M", (self._current,)))
        return self

    def line_to(self, point: Point | tuple[float, float]) -> Path:
        self._current = Point.coerce(point)
        self.commands.append(("L", (self._current,)))
        return self

    def line_by(self, direction: str | float, distance: float) -> Path:
        return self.line_to(self._current + Direction.vector(direction, distance))

    def cubic_to(
        self,
        control1: Point | tuple[float, float],
        control2: Point | tuple[float, float],
        end: Point | tuple[float, float],
    ) -> Path:
        points = (Point.coerce(control1), Point.coerce(control2), Point.coerce(end))
        self.commands.append(("C", points))
        self._current = points[-1]
        return self

    def curve_by(
        self,
        *,
        direction: str | float,
        distance: float,
        bend: float = 0.25,
    ) -> Path:
        delta = Direction.vector(direction, distance)
        end = self._current + delta
        normal = Point(-delta.y, delta.x)
        length = max(hypot_xy(normal), 1)
        bend_offset = normal * (bend * distance / length)
        control1 = self._current + delta * 0.33 + bend_offset
        control2 = self._current + delta * 0.67 + bend_offset
        return self.cubic_to(control1, control2, end)

    def quadratic_to(
        self,
        control: Point | tuple[float, float],
        end: Point | tuple[float, float],
    ) -> Path:
        points = (Point.coerce(control), Point.coerce(end))
        self.commands.append(("Q", points))
        self._current = points[-1]
        return self

    def close(self) -> Path:
        self.commands.append(("Z", ()))
        return self

    @property
    def bounds(self) -> Bounds:
        return Bounds.around(point for _, points in self.commands for point in points)

    def _translate_geometry(self, dx: float, dy: float) -> None:
        delta = Point(dx, dy)
        self.commands = [
            (command, tuple(point + delta for point in points))
            for command, points in self.commands
        ]
        self._current = self._current + delta

    def _scale_geometry(self, sx: float, sy: float, pivot: Point) -> None:
        def transform(point: Point) -> Point:
            return Point(
                pivot.x + (point.x - pivot.x) * sx,
                pivot.y + (point.y - pivot.y) * sy,
            )

        self.commands = [
            (command, tuple(transform(point) for point in points))
            for command, points in self.commands
        ]
        self._current = transform(self._current)

    def _rotate_geometry(self, degrees: float, pivot: Point) -> None:
        self.commands = [
            (
                command,
                tuple(point.rotated(degrees, pivot) for point in points),
            )
            for command, points in self.commands
        ]
        self._current = self._current.rotated(degrees, pivot)

    def flatten(self, *, steps_per_curve: int = 16) -> list[Point]:
        result: list[Point] = []
        current: Point | None = None
        subpath_start: Point | None = None
        for command, points in self.commands:
            if command == "M":
                current = points[0]
                subpath_start = current
                result.append(current)
            elif command == "L" and current is not None:
                current = points[0]
                result.append(current)
            elif command == "C" and current is not None:
                first, second, end = points
                result.extend(
                    cubic_point(current, first, second, end, index / steps_per_curve)
                    for index in range(1, steps_per_curve + 1)
                )
                current = end
            elif command == "Q" and current is not None:
                control, end = points
                result.extend(
                    quadratic_point(current, control, end, index / steps_per_curve)
                    for index in range(1, steps_per_curve + 1)
                )
                current = end
            elif command == "Z" and current is not None and subpath_start is not None:
                if current != subpath_start:
                    result.append(subpath_start)
                current = subpath_start
        return result

    @property
    def length(self) -> float:
        return sum(
            first.distance_to(second) for first, second in pairwise(self.flatten())
        )

    def point_at(self, t: float) -> Point:
        t = max(0.0, min(1.0, t))
        samples = self.flatten()
        if not samples:
            return Point(0, 0)
        if len(samples) == 1:
            return samples[0]
        lengths = [0.0]
        for first, second in pairwise(samples):
            lengths.append(lengths[-1] + first.distance_to(second))
        target = lengths[-1] * t
        for index in range(len(lengths) - 1):
            if target <= lengths[index + 1]:
                span = lengths[index + 1] - lengths[index]
                amount = 0 if span == 0 else (target - lengths[index]) / span
                return samples[index].lerp(samples[index + 1], amount)
        return samples[-1]

    def tangent_at(self, t: float) -> Point:
        epsilon = 1e-4
        return (
            self.point_at(min(1, t + epsilon)) - self.point_at(max(0, t - epsilon))
        ).normalized()

    def normal_at(self, t: float) -> Point:
        return self.tangent_at(t).perpendicular().normalized()

    def curvature_at(self, t: float) -> float:
        epsilon = 1e-3
        before = self.tangent_at(max(0, t - epsilon))
        after = self.tangent_at(min(1, t + epsilon))
        return (after - before).length / max(2 * epsilon * self.length, 1e-12)

    def anchor_at(self, t: float, name: str | None = None) -> Point | Path:
        point = self.point_at(t)
        if name is None:
            return point
        self.anchor(name, point)
        return self

    def offset(
        self, distance: float, *, samples: int = 64, id: str | None = None
    ) -> Polyline:
        points = [
            self.point_at(index / max(samples - 1, 1))
            + self.normal_at(index / max(samples - 1, 1)) * distance
            for index in range(samples)
        ]
        return Polyline(points, id=id or f"{self.id}_offset", tags=set(self.tags))

    def expand(
        self,
        width: float,
        *,
        samples: int = 64,
        id: str | None = None,
    ) -> Polygon:
        left = [
            self.point_at(index / max(samples - 1, 1))
            + self.normal_at(index / max(samples - 1, 1)) * width / 2
            for index in range(samples)
        ]
        right = [
            self.point_at(index / max(samples - 1, 1))
            - self.normal_at(index / max(samples - 1, 1)) * width / 2
            for index in reversed(range(samples))
        ]
        return Polygon(
            left + right, id=id or f"{self.id}_expanded", tags=set(self.tags)
        )

    def apply(self, modifier: Any) -> Path:
        modifier.apply(self)
        return self

    def bundle(self, **kwargs: Any) -> Any:
        from .procedural import Bundle

        return Bundle(self, **kwargs)

    def _semantic_handles(self) -> dict[str, Handle]:
        points = [
            (command_index, point_index, point)
            for command_index, (_, command_points) in enumerate(self.commands)
            for point_index, point in enumerate(command_points)
        ]

        def setter(command_index: int, point_index: int, value: Any) -> None:
            command, command_points = self.commands[command_index]
            mutable = list(command_points)
            mutable[point_index] = Point.coerce(value)
            self.commands[command_index] = (command, tuple(mutable))
            self._current = next(
                (
                    command_points[-1]
                    for command, command_points in reversed(self.commands)
                    if command_points and command != "Z"
                ),
                self._current,
            )

        return {
            f"point_{index:02d}": Handle(
                f"point_{index:02d}",
                "point",
                point,
                partial(setter, command_index, point_index),
            )
            for index, (command_index, point_index, point) in enumerate(points)
        }

    def geometry_dict(self) -> dict[str, Any]:
        return {
            "commands": [
                [command, [point.as_tuple() for point in points]]
                for command, points in self.commands
            ]
        }

    def svg_data(self) -> str:
        parts: list[str] = []
        for command, points in self.commands:
            parts.append(command)
            for point in points:
                parts.append(f"{point.x:g},{point.y:g}")
        return " ".join(parts)


def hypot_xy(point: Point) -> float:
    return hypot(point.x, point.y)


class Polyline(Node):
    def __init__(
        self,
        points: Iterable[Point | tuple[float, float]],
        *,
        id: str,
        closed: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__(id=id, **kwargs)
        self.points = [Point.coerce(point) for point in points]
        if not self.points:
            raise ValueError("Polyline requires at least one point")
        self.closed = closed

    @property
    def bounds(self) -> Bounds:
        return Bounds.around(self.points)

    @property
    def length(self) -> float:
        points = self.points + ([self.points[0]] if self.closed else [])
        return sum(first.distance_to(second) for first, second in pairwise(points))

    def point_at(self, t: float) -> Point:
        samples = resample_polyline(
            self.points + ([self.points[0]] if self.closed else []),
            101,
        )
        return samples[round(max(0, min(1, t)) * 100)]

    def _translate_geometry(self, dx: float, dy: float) -> None:
        delta = Point(dx, dy)
        self.points = [point + delta for point in self.points]

    def _scale_geometry(self, sx: float, sy: float, pivot: Point) -> None:
        self.points = [
            Point(
                pivot.x + (point.x - pivot.x) * sx,
                pivot.y + (point.y - pivot.y) * sy,
            )
            for point in self.points
        ]

    def _rotate_geometry(self, degrees: float, pivot: Point) -> None:
        self.points = [point.rotated(degrees, pivot) for point in self.points]

    def _semantic_handles(self) -> dict[str, Handle]:
        return {
            f"point_{index:02d}": Handle(
                f"point_{index:02d}",
                "point",
                point,
                partial(self._set_point, index),
            )
            for index, point in enumerate(self.points)
        }

    def _set_point(self, index: int, value: Any) -> None:
        self.points[index] = Point.coerce(value)

    def geometry_dict(self) -> dict[str, Any]:
        return {
            "points": [point.as_tuple() for point in self.points],
            "closed": self.closed,
        }

    def to_polygon(self, resolution: int = 0) -> list[Point]:
        return list(self.points)


class Polygon(Polyline):
    def __init__(
        self,
        points: Iterable[Point | tuple[float, float]],
        *,
        id: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(points, id=id, closed=True, **kwargs)

    @property
    def area(self) -> float:
        return polygon_area(self.points)

    @property
    def centroid(self) -> Point:
        return polygon_centroid(self.points)

    def contains(self, point: Point | tuple[float, float]) -> bool:
        return point_in_polygon(Point.coerce(point), self.points)


class CompoundRegion(Node):
    """A vector region with additive/subtractive contours and even-odd fill."""

    def __init__(
        self,
        contours: Iterable[tuple[Iterable[Point | tuple[float, float]], bool]],
        *,
        id: str,
        operation: str = "compound",
        **kwargs: Any,
    ) -> None:
        super().__init__(id=id, **kwargs)
        self.contours = [
            ([Point.coerce(point) for point in points], bool(additive))
            for points, additive in contours
        ]
        if not self.contours:
            raise ValueError("CompoundRegion requires contours")
        self.operation = operation
        self.style.setdefault("fill_rule", "evenodd")

    @property
    def bounds(self) -> Bounds:
        return Bounds.around(point for points, _ in self.contours for point in points)

    @property
    def area(self) -> float:
        return sum(
            polygon_area(points) * (1 if additive else -1)
            for points, additive in self.contours
        )

    def contains(self, point: Point | tuple[float, float]) -> bool:
        target = Point.coerce(point)
        result = False
        for points, additive in self.contours:
            if point_in_polygon(target, points):
                result = additive
        return result

    def _translate_geometry(self, dx: float, dy: float) -> None:
        delta = Point(dx, dy)
        self.contours = [
            ([point + delta for point in points], additive)
            for points, additive in self.contours
        ]

    def _scale_geometry(self, sx: float, sy: float, pivot: Point) -> None:
        self.contours = [
            (
                [
                    Point(
                        pivot.x + (point.x - pivot.x) * sx,
                        pivot.y + (point.y - pivot.y) * sy,
                    )
                    for point in points
                ],
                additive,
            )
            for points, additive in self.contours
        ]

    def _rotate_geometry(self, degrees: float, pivot: Point) -> None:
        self.contours = [
            ([point.rotated(degrees, pivot) for point in points], additive)
            for points, additive in self.contours
        ]

    def geometry_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "contours": [
                {
                    "points": [point.as_tuple() for point in points],
                    "additive": additive,
                }
                for points, additive in self.contours
            ],
        }

    def to_polygon(self, resolution: int = 0) -> list[Point]:
        return list(self.contours[0][0])


class Text(Node):
    def __init__(
        self,
        text: str,
        position: Point | tuple[float, float],
        *,
        id: str,
        font_size: float = 16,
        **kwargs: Any,
    ) -> None:
        super().__init__(id=id, **kwargs)
        self.text = text
        self.position = Point.coerce(position)
        self.font_size = float(font_size)

    @property
    def bounds(self) -> Bounds:
        width = len(self.text) * self.font_size * 0.6
        return Bounds(
            self.position.x,
            self.position.y - self.font_size,
            self.position.x + width,
            self.position.y,
        )

    def _translate_geometry(self, dx: float, dy: float) -> None:
        self.position = self.position + Point(dx, dy)

    def _scale_geometry(self, sx: float, sy: float, pivot: Point) -> None:
        self.position = Point(
            pivot.x + (self.position.x - pivot.x) * sx,
            pivot.y + (self.position.y - pivot.y) * sy,
        )
        self.font_size *= (abs(sx) + abs(sy)) / 2

    def _rotate_geometry(self, degrees: float, pivot: Point) -> None:
        self.position = self.position.rotated(degrees, pivot)
        self.metadata["rotation"] = self.metadata.get("rotation", 0.0) + degrees

    def geometry_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "position": self.position.as_tuple(),
            "font_size": self.font_size,
            "rotation": self.metadata.get("rotation", 0.0),
        }


def as_polygon(node: Node, resolution: int = 48) -> list[Point]:
    converter = getattr(node, "to_polygon", None)
    if converter:
        return list(converter(resolution))
    if isinstance(node, Path):
        return node.flatten()
    bounds = node.bounds
    return [
        Point(bounds.left, bounds.top),
        Point(bounds.right, bounds.top),
        Point(bounds.right, bounds.bottom),
        Point(bounds.left, bounds.bottom),
    ]
