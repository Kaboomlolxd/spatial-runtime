from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from math import atan2, cos, hypot, radians, sin


@dataclass(frozen=True, slots=True)
class Point:
    """An immutable 2D point/vector."""

    x: float
    y: float

    def __add__(self, other: Point) -> Point:
        return Point(self.x + other.x, self.y + other.y)

    def __sub__(self, other: Point) -> Point:
        return Point(self.x - other.x, self.y - other.y)

    def __mul__(self, scalar: float) -> Point:
        return Point(self.x * scalar, self.y * scalar)

    __rmul__ = __mul__

    def __truediv__(self, scalar: float) -> Point:
        return Point(self.x / scalar, self.y / scalar)

    def distance_to(self, other: Point) -> float:
        return hypot(other.x - self.x, other.y - self.y)

    @property
    def length(self) -> float:
        return hypot(self.x, self.y)

    def normalized(self) -> Point:
        length = self.length
        return Point(0, 0) if length == 0 else self / length

    def dot(self, other: Point) -> float:
        return self.x * other.x + self.y * other.y

    def cross(self, other: Point) -> float:
        return self.x * other.y - self.y * other.x

    def perpendicular(self) -> Point:
        return Point(-self.y, self.x)

    def lerp(self, other: Point, amount: float) -> Point:
        return self + (other - self) * amount

    def angle_to(self, other: Point) -> float:
        return atan2(other.y - self.y, other.x - self.x)

    def rotated(self, degrees: float, around: Point | None = None) -> Point:
        origin = around or Point(0, 0)
        angle = radians(degrees)
        relative = self - origin
        return Point(
            origin.x + relative.x * cos(angle) - relative.y * sin(angle),
            origin.y + relative.x * sin(angle) + relative.y * cos(angle),
        )

    def as_tuple(self) -> tuple[float, float]:
        return (self.x, self.y)

    @classmethod
    def coerce(cls, value: Point | tuple[float, float]) -> Point:
        if isinstance(value, Point):
            return value
        x, y = value
        return cls(float(x), float(y))


@dataclass(frozen=True, slots=True)
class Bounds:
    """Axis-aligned world-space bounds."""

    left: float
    top: float
    right: float
    bottom: float

    def __post_init__(self) -> None:
        if self.right < self.left or self.bottom < self.top:
            raise ValueError("Bounds require right >= left and bottom >= top")

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.bottom - self.top

    @property
    def center(self) -> Point:
        return Point((self.left + self.right) / 2, (self.top + self.bottom) / 2)

    @property
    def area(self) -> float:
        return self.width * self.height

    def contains(self, point: Point) -> bool:
        return self.left <= point.x <= self.right and self.top <= point.y <= self.bottom

    def contains_bounds(self, other: Bounds) -> bool:
        return (
            self.left <= other.left
            and self.top <= other.top
            and self.right >= other.right
            and self.bottom >= other.bottom
        )

    def intersects(self, other: Bounds) -> bool:
        return not (
            self.right < other.left
            or other.right < self.left
            or self.bottom < other.top
            or other.bottom < self.top
        )

    def intersection(self, other: Bounds) -> Bounds | None:
        if not self.intersects(other):
            return None
        return Bounds(
            max(self.left, other.left),
            max(self.top, other.top),
            min(self.right, other.right),
            min(self.bottom, other.bottom),
        )

    def overlap_ratio(self, other: Bounds, *, relative_to: str = "self") -> float:
        overlap = self.intersection(other)
        if overlap is None:
            return 0.0
        denominator = {
            "self": self.area,
            "other": other.area,
            "union": self.area + other.area - overlap.area,
        }[relative_to]
        return overlap.area / denominator if denominator else 0.0

    def union(self, other: Bounds) -> Bounds:
        return Bounds(
            min(self.left, other.left),
            min(self.top, other.top),
            max(self.right, other.right),
            max(self.bottom, other.bottom),
        )

    def expand(self, amount: float) -> Bounds:
        return Bounds(
            self.left - amount,
            self.top - amount,
            self.right + amount,
            self.bottom + amount,
        )

    def translated(self, dx: float, dy: float) -> Bounds:
        return Bounds(
            self.left + dx,
            self.top + dy,
            self.right + dx,
            self.bottom + dy,
        )

    def anchor(self, name: str) -> Point:
        anchors = {
            "center": self.center,
            "top": Point(self.center.x, self.top),
            "bottom": Point(self.center.x, self.bottom),
            "left": Point(self.left, self.center.y),
            "right": Point(self.right, self.center.y),
            "top_left": Point(self.left, self.top),
            "top_right": Point(self.right, self.top),
            "bottom_left": Point(self.left, self.bottom),
            "bottom_right": Point(self.right, self.bottom),
        }
        normalized = name.removeprefix("bounds.")
        try:
            return anchors[normalized]
        except KeyError as exc:
            raise KeyError(f"Unknown automatic anchor: {name}") from exc

    def as_tuple(self) -> tuple[float, float, float, float]:
        return (self.left, self.top, self.right, self.bottom)

    @classmethod
    def around(cls, points: Iterable[Point]) -> Bounds:
        items = list(points)
        if not items:
            return cls(0, 0, 0, 0)
        return cls(
            min(point.x for point in items),
            min(point.y for point in items),
            max(point.x for point in items),
            max(point.y for point in items),
        )


@dataclass(slots=True)
class Frame:
    """A nestable coordinate frame.

    Frame coordinates are normalized by default: (-1, -1) is the top-left,
    (0, 0) is the center, and (1, 1) is the bottom-right.
    """

    center: Point
    width: float
    height: float
    rotation: float = 0.0
    parent: Frame | None = None

    def __post_init__(self) -> None:
        self.center = Point.coerce(self.center)
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Frame width and height must be positive")

    def point(self, x: float, y: float, *, normalized: bool = True) -> Point:
        if normalized:
            local = Point(x * self.width / 2, y * self.height / 2)
        else:
            local = Point(x, y)
        local = local.rotated(self.rotation)
        parent_point = self.center + local
        return (
            self.parent.to_world(parent_point, normalized=False)
            if self.parent
            else parent_point
        )

    def to_world(
        self, point: Point | tuple[float, float], *, normalized: bool = True
    ) -> Point:
        point = Point.coerce(point)
        return self.point(point.x, point.y, normalized=normalized)

    def from_world(
        self, point: Point | tuple[float, float], *, normalized: bool = True
    ) -> Point:
        point = Point.coerce(point)
        if self.parent:
            point = self.parent.from_world(point, normalized=False)
        local = (point - self.center).rotated(-self.rotation)
        if normalized:
            return Point(local.x * 2 / self.width, local.y * 2 / self.height)
        return local

    @property
    def bounds(self) -> Bounds:
        corners = [
            self.point(-1, -1),
            self.point(1, -1),
            self.point(1, 1),
            self.point(-1, 1),
        ]
        return Bounds.around(corners)

    def anchor(self, name: str) -> Point:
        return self.bounds.anchor(name)

    def child(
        self,
        *,
        center: Point | tuple[float, float] = (0, 0),
        width: float = 1.0,
        height: float = 1.0,
        rotation: float = 0.0,
        normalized: bool = True,
    ) -> Frame:
        center_point = self.to_world(center, normalized=normalized)
        actual_width = self.width * width if normalized else width
        actual_height = self.height * height if normalized else height
        return Frame(
            center_point, actual_width, actual_height, self.rotation + rotation
        )

    def translated(self, dx: float, dy: float) -> Frame:
        return Frame(
            self.center + Point(dx, dy),
            self.width,
            self.height,
            self.rotation,
            self.parent,
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "center": self.center.as_tuple(),
            "width": self.width,
            "height": self.height,
            "rotation": self.rotation,
        }


class Direction:
    """Semantic direction helpers used by relative path construction."""

    _ANGLES = {
        "right": 0,
        "down-right": 45,
        "down": 90,
        "down-left": 135,
        "left": 180,
        "up-left": 225,
        "up": 270,
        "up-right": 315,
        "inward": 0,
        "outward": 180,
    }

    @classmethod
    def vector(cls, direction: str | float, distance: float = 1.0) -> Point:
        angle = (
            float(direction)
            if isinstance(direction, (int, float))
            else cls._ANGLES[direction]
        )
        angle_radians = radians(angle)
        return Point(cos(angle_radians) * distance, sin(angle_radians) * distance)

    @staticmethod
    def up(distance: float) -> Point:
        return Point(0, -distance)

    @staticmethod
    def down(distance: float) -> Point:
        return Point(0, distance)

    @staticmethod
    def left(distance: float) -> Point:
        return Point(-distance, 0)

    @staticmethod
    def right(distance: float) -> Point:
        return Point(distance, 0)


def pairwise(points: Iterable[Point]) -> Iterator[tuple[Point, Point]]:
    iterator = iter(points)
    try:
        previous = next(iterator)
    except StopIteration:
        return
    for current in iterator:
        yield previous, current
        previous = current


def lerp(start: float, end: float, amount: float) -> float:
    return start + (end - start) * amount


def cubic_point(p0: Point, p1: Point, p2: Point, p3: Point, t: float) -> Point:
    inverse = 1 - t
    return (
        p0 * (inverse**3)
        + p1 * (3 * inverse * inverse * t)
        + p2 * (3 * inverse * t * t)
        + p3 * (t**3)
    )


def quadratic_point(p0: Point, p1: Point, p2: Point, t: float) -> Point:
    inverse = 1 - t
    return p0 * (inverse * inverse) + p1 * (2 * inverse * t) + p2 * (t * t)


def polygon_area(points: Iterable[Point]) -> float:
    items = list(points)
    if len(items) < 3:
        return 0.0
    return (
        abs(
            sum(
                first.x * second.y - second.x * first.y
                for first, second in pairwise(items + [items[0]])
            )
        )
        / 2
    )


def polygon_centroid(points: Iterable[Point]) -> Point:
    items = list(points)
    if len(items) < 3:
        return Bounds.around(items).center
    signed_twice_area = sum(
        first.x * second.y - second.x * first.y
        for first, second in pairwise(items + [items[0]])
    )
    if abs(signed_twice_area) < 1e-12:
        return Bounds.around(items).center
    x = 0.0
    y = 0.0
    for first, second in pairwise(items + [items[0]]):
        cross = first.x * second.y - second.x * first.y
        x += (first.x + second.x) * cross
        y += (first.y + second.y) * cross
    return Point(x / (3 * signed_twice_area), y / (3 * signed_twice_area))


def point_in_polygon(point: Point, polygon: Iterable[Point]) -> bool:
    points = list(polygon)
    if len(points) < 3:
        return False
    inside = False
    previous = points[-1]
    for current in points:
        if ((current.y > point.y) != (previous.y > point.y)) and (
            point.x
            < (previous.x - current.x)
            * (point.y - current.y)
            / ((previous.y - current.y) or 1e-12)
            + current.x
        ):
            inside = not inside
        previous = current
    return inside


def convex_hull(points: Iterable[Point]) -> list[Point]:
    unique = sorted(set(points), key=lambda point: (point.x, point.y))
    if len(unique) <= 1:
        return unique

    def cross(origin: Point, first: Point, second: Point) -> float:
        return (first - origin).cross(second - origin)

    lower: list[Point] = []
    for point in unique:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 0:
            lower.pop()
        lower.append(point)
    upper: list[Point] = []
    for point in reversed(unique):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 0:
            upper.pop()
        upper.append(point)
    return lower[:-1] + upper[:-1]


def resample_polyline(points: Iterable[Point], count: int) -> list[Point]:
    items = list(points)
    if not items or count <= 0:
        return []
    if len(items) == 1:
        return [items[0]] * count
    lengths = [0.0]
    for first, second in pairwise(items):
        lengths.append(lengths[-1] + first.distance_to(second))
    total = lengths[-1]
    if total == 0:
        return [items[0]] * count
    result: list[Point] = []
    segment = 0
    for index in range(count):
        target = total * index / max(count - 1, 1)
        while segment < len(lengths) - 2 and lengths[segment + 1] < target:
            segment += 1
        span = lengths[segment + 1] - lengths[segment]
        amount = 0 if span == 0 else (target - lengths[segment]) / span
        result.append(items[segment].lerp(items[segment + 1], amount))
    return result


def clip_convex(subject: Iterable[Point], clip: Iterable[Point]) -> list[Point]:
    """Sutherland-Hodgman clipping for convex clip polygons."""
    output = list(subject)
    clip_points = list(clip)
    if len(output) < 3 or len(clip_points) < 3:
        return []
    orientation = sum(
        a.x * b.y - b.x * a.y for a, b in pairwise(clip_points + [clip_points[0]])
    )

    def inside(point: Point, edge_start: Point, edge_end: Point) -> bool:
        value = (edge_end - edge_start).cross(point - edge_start)
        return value >= -1e-9 if orientation >= 0 else value <= 1e-9

    def intersection(
        start: Point,
        end: Point,
        edge_start: Point,
        edge_end: Point,
    ) -> Point:
        first = end - start
        second = edge_end - edge_start
        denominator = first.cross(second)
        if abs(denominator) < 1e-12:
            return end
        amount = (edge_start - start).cross(second) / denominator
        return start + first * amount

    for edge_start, edge_end in pairwise(clip_points + [clip_points[0]]):
        input_points = output
        output = []
        if not input_points:
            break
        previous = input_points[-1]
        for current in input_points:
            if inside(current, edge_start, edge_end):
                if not inside(previous, edge_start, edge_end):
                    output.append(intersection(previous, current, edge_start, edge_end))
                output.append(current)
            elif inside(previous, edge_start, edge_end):
                output.append(intersection(previous, current, edge_start, edge_end))
            previous = current
    return output
