from __future__ import annotations

from dataclasses import dataclass, field
from math import isclose
from typing import Any

from .geometry import Point
from .node import Node
from .primitives import Line


@dataclass(slots=True)
class Relation:
    kind: str
    source: str
    target: str | tuple[str, ...]
    parameters: dict[str, Any] = field(default_factory=dict)

    @property
    def description(self) -> str:
        return f"{self.kind}({self.source}, {self.target})"


def inside(first: Node, second: Node) -> bool:
    return second.bounds.contains_bounds(first.bounds)


def outside(first: Node, second: Node) -> bool:
    return not first.bounds.intersects(second.bounds)


def touching(first: Node, second: Node, *, tolerance: float = 1e-6) -> bool:
    a = first.bounds
    b = second.bounds
    horizontal = (
        isclose(a.right, b.left, abs_tol=tolerance)
        or isclose(b.right, a.left, abs_tol=tolerance)
    ) and not (a.bottom < b.top or b.bottom < a.top)
    vertical = (
        isclose(a.bottom, b.top, abs_tol=tolerance)
        or isclose(b.bottom, a.top, abs_tol=tolerance)
    ) and not (a.right < b.left or b.right < a.left)
    return horizontal or vertical


def above(first: Node, second: Node) -> bool:
    return first.bounds.bottom <= second.bounds.top


def below(first: Node, second: Node) -> bool:
    return first.bounds.top >= second.bounds.bottom


def left_of(first: Node, second: Node) -> bool:
    return first.bounds.right <= second.bounds.left


def right_of(first: Node, second: Node) -> bool:
    return first.bounds.left >= second.bounds.right


def centered_on(first: Node, second: Node, *, tolerance: float = 1e-6) -> bool:
    return first.center.distance_to(second.center) <= tolerance


def aligned_with(
    first: Node,
    second: Node,
    *,
    axis: str,
    tolerance: float = 1e-6,
) -> bool:
    first_value = first.center.x if axis == "x" else first.center.y
    second_value = second.center.x if axis == "x" else second.center.y
    return isclose(first_value, second_value, abs_tol=tolerance)


def parallel(first: Line, second: Line, *, tolerance: float = 1e-6) -> bool:
    return abs((first.end - first.start).cross(second.end - second.start)) <= tolerance


def perpendicular(first: Line, second: Line, *, tolerance: float = 1e-6) -> bool:
    return abs((first.end - first.start).dot(second.end - second.start)) <= tolerance


def between(
    candidate: Node, first: Node, second: Node, *, tolerance: float = 1e-6
) -> bool:
    segment = second.center - first.center
    relative = candidate.center - first.center
    if abs(segment.cross(relative)) > tolerance:
        return False
    projection = relative.dot(segment)
    return -tolerance <= projection <= segment.dot(segment) + tolerance


def attach(
    node: Node,
    target: Node,
    *,
    node_anchor: str = "center",
    target_anchor: str = "center",
    offset: Point | None = None,
) -> Node:
    source = node.anchor(node_anchor)
    destination = target.anchor(target_anchor)
    assert isinstance(source, Point) and isinstance(destination, Point)
    desired = destination + (offset or Point(0, 0))
    return node.move(desired.x - source.x, desired.y - source.y)
