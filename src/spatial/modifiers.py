from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from math import pi, radians
from random import Random
from typing import Any, Literal

from .geometry import Bounds, Point
from .node import Node
from .primitives import (
    Circle,
    CompoundRegion,
    Ellipse,
    Line,
    Path,
    Polyline,
    Rect,
    Text,
)


class Modifier:
    def apply(self, node: Node) -> Node:
        raise NotImplementedError


@dataclass(slots=True)
class Stretch(Modifier):
    axis: str
    amount: float
    pivot: str | Point = "center"

    def apply(self, node: Node) -> Node:
        node.scale(
            self.amount if self.axis == "x" else 1,
            self.amount if self.axis == "y" else 1,
            pivot=self.pivot,
        )
        return node


@dataclass(slots=True)
class Squash(Stretch):
    pass


@dataclass(slots=True)
class Bend(Modifier):
    angle: float
    pivot: str | Point = "bottom"
    axis: str = "y"

    def apply(self, node: Node) -> Node:
        bounds = node.bounds
        pivot = node._resolve_pivot(self.pivot)
        total = radians(self.angle)

        def deform(point: Point) -> Point:
            if self.axis == "y":
                amount = (point.y - bounds.top) / max(bounds.height, 1e-12)
                local_angle = total * amount
                relative = point - pivot
                return pivot + relative.rotated(local_angle * 180 / pi)
            amount = (point.x - bounds.left) / max(bounds.width, 1e-12)
            local_angle = total * amount
            relative = point - pivot
            return pivot + relative.rotated(local_angle * 180 / pi)

        map_points(node, deform)
        return node


@dataclass(slots=True)
class Warp(Modifier):
    top_width: float = 1.0
    bottom_width: float = 1.0
    left_height: float = 1.0
    right_height: float = 1.0

    def apply(self, node: Node) -> Node:
        bounds = node.bounds
        center = bounds.center

        def deform(point: Point) -> Point:
            vertical = (point.y - bounds.top) / max(bounds.height, 1e-12)
            horizontal = (point.x - bounds.left) / max(bounds.width, 1e-12)
            width_scale = (
                self.top_width + (self.bottom_width - self.top_width) * vertical
            )
            height_scale = (
                self.left_height + (self.right_height - self.left_height) * horizontal
            )
            return Point(
                center.x + (point.x - center.x) * width_scale,
                center.y + (point.y - center.y) * height_scale,
            )

        map_points(node, deform)
        return node


@dataclass(slots=True)
class Taper(Modifier):
    start: float
    end: float
    axis: str = "y"

    def apply(self, node: Node) -> Node:
        bounds = node.bounds
        center = bounds.center

        def deform(point: Point) -> Point:
            amount = (
                (point.y - bounds.top) / max(bounds.height, 1e-12)
                if self.axis == "y"
                else (point.x - bounds.left) / max(bounds.width, 1e-12)
            )
            scale = self.start + (self.end - self.start) * amount
            if self.axis == "y":
                return Point(center.x + (point.x - center.x) * scale, point.y)
            return Point(point.x, center.y + (point.y - center.y) * scale)

        map_points(node, deform)
        return node


@dataclass(slots=True)
class Noise(Modifier):
    amount: float
    seed: str | int = 0

    def apply(self, node: Node) -> Node:
        random = Random(str(self.seed))
        map_points(
            node,
            lambda point: (
                point
                + Point(
                    random.uniform(-self.amount, self.amount),
                    random.uniform(-self.amount, self.amount),
                )
            ),
        )
        return node


@dataclass(slots=True)
class Smooth(Modifier):
    amount: float = 0.5
    iterations: int = 1

    def apply(self, node: Node) -> Node:
        if isinstance(node, Path):
            points = node.flatten()
            closed = any(command == "Z" for command, _ in node.commands)
            _smooth_list(points, self.amount, self.iterations, closed)
            node.commands = (
                [("M", (points[0],))]
                + [("L", (point,)) for point in points[1:]]
                + ([("Z", ())] if closed else [])
            )
            node._current = points[-1]
        elif isinstance(node, Polyline):
            _smooth_list(node.points, self.amount, self.iterations, node.closed)
        return node


@dataclass(slots=True)
class CagePoint:
    name: str
    original: Point
    point: Point

    def move(self, dx: float = 0, dy: float = 0) -> CagePoint:
        self.point = self.point + Point(dx, dy)
        return self


class Cage:
    def __init__(self, node: Node, *, rows: int = 3, cols: int = 3) -> None:
        if rows < 2 or cols < 2:
            raise ValueError("Cage requires at least 2 rows and 2 columns")
        self.node = node
        self.rows = rows
        self.cols = cols
        self.points: dict[str, CagePoint] = {}
        bounds = node.bounds
        for row in range(rows):
            for col in range(cols):
                point = Point(
                    bounds.left + bounds.width * col / (cols - 1),
                    bounds.top + bounds.height * row / (rows - 1),
                )
                name = f"{row}_{col}"
                self.points[name] = CagePoint(name, point, point)
        self._aliases = {
            "top_left": "0_0",
            "top_right": f"0_{cols - 1}",
            "bottom_left": f"{rows - 1}_0",
            "bottom_right": f"{rows - 1}_{cols - 1}",
            "center": f"{rows // 2}_{cols // 2}",
            "middle_left": f"{rows // 2}_0",
            "middle_right": f"{rows // 2}_{cols - 1}",
            "top_center": f"0_{cols // 2}",
            "bottom_center": f"{rows - 1}_{cols // 2}",
        }

    def __getitem__(self, name: str) -> CagePoint:
        return self.points[self._aliases.get(name, name)]

    def __enter__(self) -> Cage:
        return self

    def __exit__(
        self,
        exception_type: Any,
        exception: Any,
        traceback: Any,
    ) -> Literal[False]:
        if exception_type is not None:
            return False
        controls = list(self.points.values())

        def deform(point: Point) -> Point:
            weighted = Point(0, 0)
            total = 0.0
            for control in controls:
                distance = point.distance_to(control.original)
                if distance < 1e-9:
                    return point + (control.point - control.original)
                weight = 1 / (distance * distance)
                weighted += (control.point - control.original) * weight
                total += weight
            return point + weighted / total if total else point

        map_points(self.node, deform)
        return False


def map_points(node: Node, transform: Callable[[Point], Point]) -> None:
    if isinstance(node, Path):
        node.commands = [
            (command, tuple(transform(point) for point in points))
            for command, points in node.commands
        ]
        node._current = transform(node._current)
    elif isinstance(node, Polyline):
        node.points = [transform(point) for point in node.points]
    elif isinstance(node, CompoundRegion):
        node.contours = [
            ([transform(point) for point in points], additive)
            for points, additive in node.contours
        ]
    elif isinstance(node, Line):
        node.start = transform(node.start)
        node.end = transform(node.end)
    elif isinstance(node, (Circle, Ellipse)):
        node.center_point = transform(node.center_point)
    elif isinstance(node, Rect):
        corners = [transform(point) for point in node.to_polygon()]
        bounds = Bounds.around(corners)
        node.x, node.y = bounds.left, bounds.top
        node.width, node.height = bounds.width, bounds.height
        node.rotation = 0
    elif isinstance(node, Text):
        node.position = transform(node.position)
    else:
        for child in getattr(node, "children", ()):
            map_points(child, transform)
    node._anchors = {name: transform(point) for name, point in node._anchors.items()}


def _smooth_list(
    points: list[Point],
    amount: float,
    iterations: int,
    closed: bool,
) -> None:
    for _ in range(iterations):
        original = list(points)
        for index in range(len(points)):
            if not closed and index in {0, len(points) - 1}:
                continue
            before = original[index - 1]
            after = original[(index + 1) % len(points)]
            midpoint = (before + after) / 2
            points[index] = original[index].lerp(midpoint, amount)
