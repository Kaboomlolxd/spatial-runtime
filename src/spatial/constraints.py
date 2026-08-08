from __future__ import annotations

from dataclasses import dataclass
from math import atan2, degrees, hypot
from typing import Protocol

from .geometry import Point
from .protocols import SceneProtocol


class Constraint(Protocol):
    @property
    def description(self) -> str: ...

    def apply(self, scene: SceneProtocol) -> float:
        """Apply a correction and return the magnitude moved."""


@dataclass(slots=True)
class AlignConstraint:
    source: str
    target: str
    axis: str

    @property
    def description(self) -> str:
        return f"align {self.source} with {self.target} on {self.axis}"

    def apply(self, scene: SceneProtocol) -> float:
        source_node, source_anchor = scene.resolve_anchor(self.source)
        _, target_anchor = scene.resolve_anchor(self.target)
        if self.axis == "x":
            delta = Point(target_anchor.x - source_anchor.x, 0)
        elif self.axis == "y":
            delta = Point(0, target_anchor.y - source_anchor.y)
        else:
            raise ValueError("Alignment axis must be 'x' or 'y'")
        source_node.move(delta.x, delta.y)
        return hypot(delta.x, delta.y)


@dataclass(slots=True)
class OffsetConstraint:
    source: str
    target: str
    offset: Point

    @property
    def description(self) -> str:
        return f"offset {self.source} from {self.target} by {self.offset.as_tuple()}"

    def apply(self, scene: SceneProtocol) -> float:
        source_node, source_anchor = scene.resolve_anchor(self.source)
        _, target_anchor = scene.resolve_anchor(self.target)
        desired = target_anchor + self.offset
        delta = desired - source_anchor
        source_node.move(delta.x, delta.y)
        return hypot(delta.x, delta.y)


@dataclass(slots=True)
class DistanceConstraint:
    source: str
    target: str
    distance: float

    @property
    def description(self) -> str:
        return f"distance {self.source} from {self.target} = {self.distance:g}"

    def apply(self, scene: SceneProtocol) -> float:
        source_node, source_anchor = scene.resolve_anchor(self.source)
        _, target_anchor = scene.resolve_anchor(self.target)
        delta = source_anchor - target_anchor
        current = hypot(delta.x, delta.y)
        direction = Point(1, 0) if current == 0 else delta / current
        desired = target_anchor + direction * self.distance
        correction = desired - source_anchor
        source_node.move(correction.x, correction.y)
        return hypot(correction.x, correction.y)


@dataclass(slots=True)
class InsideConstraint:
    source: str
    container: str
    padding: float = 0.0

    @property
    def description(self) -> str:
        return f"keep {self.source} inside {self.container} padding={self.padding:g}"

    def apply(self, scene: SceneProtocol) -> float:
        node = scene[self.source]
        container = scene[self.container].bounds
        bounds = node.bounds
        dx = 0.0
        dy = 0.0
        if bounds.left < container.left + self.padding:
            dx = container.left + self.padding - bounds.left
        elif bounds.right > container.right - self.padding:
            dx = container.right - self.padding - bounds.right
        if bounds.top < container.top + self.padding:
            dy = container.top + self.padding - bounds.top
        elif bounds.bottom > container.bottom - self.padding:
            dy = container.bottom - self.padding - bounds.bottom
        node.move(dx, dy)
        return hypot(dx, dy)


@dataclass(slots=True)
class MinimumGapConstraint:
    source: str
    target: str
    axis: str
    gap: float
    direction: int = 1

    @property
    def description(self) -> str:
        operator = "below/right of" if self.direction > 0 else "above/left of"
        return (
            f"{self.source} {operator} {self.target} by >= {self.gap:g} on {self.axis}"
        )

    def apply(self, scene: SceneProtocol) -> float:
        source_node, source = scene.resolve_anchor(self.source)
        _, target = scene.resolve_anchor(self.target)
        source_value = source.x if self.axis == "x" else source.y
        target_value = target.x if self.axis == "x" else target.y
        actual = (source_value - target_value) * self.direction
        if actual >= self.gap:
            return 0.0
        correction = (self.gap - actual) * self.direction
        source_node.move(
            correction if self.axis == "x" else 0, correction if self.axis == "y" else 0
        )
        return abs(correction)


@dataclass(slots=True)
class ParallelConstraint:
    source: str
    target: str
    perpendicular: bool = False

    @property
    def description(self) -> str:
        relation = "perpendicular" if self.perpendicular else "parallel"
        return f"{self.source} {relation} to {self.target}"

    def apply(self, scene: SceneProtocol) -> float:
        source = scene[self.source]
        target = scene[self.target]
        source_geometry = source.geometry_dict()
        target_geometry = target.geometry_dict()
        if not all(key in source_geometry for key in ("start", "end")) or not all(
            key in target_geometry for key in ("start", "end")
        ):
            raise TypeError("Parallel constraints require line-like nodes")
        source_start = Point.coerce(source_geometry["start"])
        source_end = Point.coerce(source_geometry["end"])
        target_start = Point.coerce(target_geometry["start"])
        target_end = Point.coerce(target_geometry["end"])
        source_angle = degrees(
            atan2((source_end - source_start).y, (source_end - source_start).x)
        )
        target_angle = degrees(
            atan2((target_end - target_start).y, (target_end - target_start).x)
        )
        desired = target_angle + (90 if self.perpendicular else 0)
        correction = desired - source_angle
        source.rotate(correction)
        return abs(correction)


@dataclass(frozen=True, slots=True)
class SolveReport:
    iterations: int
    max_correction: float
    converged: bool


class ConstraintEngine:
    def __init__(self, constraints: list[Constraint] | None = None) -> None:
        self.constraints: list[Constraint] = list(constraints or ())

    def add(self, constraint: Constraint) -> Constraint:
        self.constraints.append(constraint)
        return constraint

    def solve(
        self,
        scene: SceneProtocol,
        *,
        max_iterations: int = 20,
        tolerance: float = 1e-6,
    ) -> SolveReport:
        maximum = 0.0
        for iteration in range(1, max_iterations + 1):
            maximum = 0.0
            for constraint in self.constraints:
                maximum = max(maximum, constraint.apply(scene))
            if maximum <= tolerance:
                return SolveReport(iteration, maximum, True)
        return SolveReport(max_iterations, maximum, False)


class Placement:
    """Fluent relational placement for an existing scene node."""

    def __init__(self, scene: SceneProtocol, node_id: str) -> None:
        self.scene = scene
        self.node = scene[node_id]

    def left_of(self, target: str, *, by: float) -> Placement:
        _, target_point = self.scene.resolve_anchor(target)
        source = self.node.anchor("center")
        assert isinstance(source, Point)
        self.node.move(target_point.x - by - source.x, 0)
        return self

    def right_of(self, target: str, *, by: float) -> Placement:
        _, target_point = self.scene.resolve_anchor(target)
        source = self.node.anchor("center")
        assert isinstance(source, Point)
        self.node.move(target_point.x + by - source.x, 0)
        return self

    def above(self, target: str, *, by: float) -> Placement:
        _, target_point = self.scene.resolve_anchor(target)
        source = self.node.anchor("center")
        assert isinstance(source, Point)
        self.node.move(0, target_point.y - by - source.y)
        return self

    def below(self, target: str, *, by: float) -> Placement:
        _, target_point = self.scene.resolve_anchor(target)
        source = self.node.anchor("center")
        assert isinstance(source, Point)
        self.node.move(0, target_point.y + by - source.y)
        return self

    def centered_on(self, target: str) -> Placement:
        _, target_point = self.scene.resolve_anchor(target)
        self.node.move_to(target_point)
        return self

    def inside(self, target: str, *, padding: float = 0) -> Placement:
        container = self.scene[target].bounds
        bounds = self.node.bounds
        dx = 0.0
        dy = 0.0
        if bounds.left < container.left + padding:
            dx = container.left + padding - bounds.left
        elif bounds.right > container.right - padding:
            dx = container.right - padding - bounds.right
        if bounds.top < container.top + padding:
            dy = container.top + padding - bounds.top
        elif bounds.bottom > container.bottom - padding:
            dy = container.bottom - padding - bounds.bottom
        self.node.move(dx, dy)
        return self

    def attached_to(
        self,
        target: str,
        *,
        anchor: str = "center",
        offset: Point | tuple[float, float] = (0, 0),
    ) -> Placement:
        _, target_point = self.scene.resolve_anchor(
            target if "." in target else f"{target}.{anchor}"
        )
        self.node.move_to(target_point + Point.coerce(offset))
        return self
