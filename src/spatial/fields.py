from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from math import cos, radians, sin
from random import Random
from typing import Protocol

from .geometry import Point
from .primitives import Polyline


class Field(Protocol):
    def sample(self, point: Point) -> Point: ...

    def trace(
        self,
        start: Point | tuple[float, float],
        *,
        steps: int = 50,
        step_size: float = 5,
        id: str = "field_trace",
    ) -> Polyline: ...


class BaseField:
    def sample(self, point: Point) -> Point:
        raise NotImplementedError

    def trace(
        self,
        start: Point | tuple[float, float],
        *,
        steps: int = 50,
        step_size: float = 5,
        id: str = "field_trace",
    ) -> Polyline:
        point = Point.coerce(start)
        points = [point]
        for _ in range(steps):
            direction = self.sample(point).normalized()
            point = point + direction * step_size
            points.append(point)
        return Polyline(points, id=id, tags={"field", "trace"})


@dataclass(slots=True)
class _DirectionControl:
    field: DirectionField
    point: Point

    def direction(self, degrees: float) -> DirectionField:
        angle = radians(degrees)
        self.field.controls.append((self.point, Point(cos(angle), sin(angle))))
        return self.field


class DirectionField(BaseField):
    def __init__(self) -> None:
        self.controls: list[tuple[Point, Point]] = []

    def at(self, point: Point | tuple[float, float]) -> _DirectionControl:
        return _DirectionControl(self, Point.coerce(point))

    def sample(self, point: Point) -> Point:
        if not self.controls:
            return Point(1, 0)
        result = Point(0, 0)
        total = 0.0
        for control, direction in self.controls:
            distance = point.distance_to(control)
            if distance < 1e-9:
                return direction
            weight = 1 / (distance * distance)
            result += direction * weight
            total += weight
        return (result / total).normalized()


@dataclass(slots=True)
class GravityField(BaseField):
    direction: Point = Point(0, 1)
    strength: float = 1.0

    def sample(self, point: Point) -> Point:
        return self.direction.normalized() * self.strength


@dataclass(slots=True)
class RadialField(BaseField):
    center: Point
    strength: float = 1.0

    def sample(self, point: Point) -> Point:
        return (point - self.center).normalized() * self.strength


@dataclass(slots=True)
class CurlField(BaseField):
    center: Point
    strength: float = 1.0

    def sample(self, point: Point) -> Point:
        return (point - self.center).perpendicular().normalized() * self.strength


@dataclass(slots=True)
class AttractorField(BaseField):
    center: Point
    strength: float = 1.0

    def sample(self, point: Point) -> Point:
        distance = max(point.distance_to(self.center), 1e-6)
        return (self.center - point).normalized() * (self.strength / distance)


@dataclass(slots=True)
class RepulsionField(BaseField):
    center: Point
    strength: float = 1.0

    def sample(self, point: Point) -> Point:
        distance = max(point.distance_to(self.center), 1e-6)
        return (point - self.center).normalized() * (self.strength / distance)


class NoiseField(BaseField):
    def __init__(self, *, seed: str | int = 0, scale: float = 50) -> None:
        self.seed = str(seed)
        self.scale = scale

    def sample(self, point: Point) -> Point:
        cell_x = int(point.x / self.scale)
        cell_y = int(point.y / self.scale)
        digest = sha256(f"{self.seed}:{cell_x}:{cell_y}".encode()).digest()
        random = Random(int.from_bytes(digest[:8], "big"))
        angle = random.random() * 6.283185307179586
        return Point(cos(angle), sin(angle))


class CompositeField(BaseField):
    def __init__(self, *fields: BaseField) -> None:
        self.fields = fields

    def sample(self, point: Point) -> Point:
        result = Point(0, 0)
        for field in self.fields:
            result += field.sample(point)
        return result
