from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
from contextvars import ContextVar
from copy import deepcopy
from hashlib import sha256
from math import cos, pi, sin
from random import Random
from typing import Any, Literal

from .geometry import Point, point_in_polygon
from .node import Group, Node
from .primitives import Path, Polygon, Polyline, as_polygon

_CURRENT_VARIATION: ContextVar[Variation | None] = ContextVar(
    "spatial_variation", default=None
)


class Variation(AbstractContextManager["Variation"]):
    def __init__(self, seed: str | int) -> None:
        self.seed = str(seed)
        digest = sha256(self.seed.encode()).digest()
        self.random = Random(int.from_bytes(digest[:16], "big"))
        self._token: Any = None

    def __enter__(self) -> Variation:
        self._token = _CURRENT_VARIATION.set(self)
        return self

    def __exit__(
        self,
        exception_type: Any,
        exception: Any,
        traceback: Any,
    ) -> Literal[False]:
        _CURRENT_VARIATION.reset(self._token)
        return False

    def uniform(self, minimum: float, maximum: float) -> float:
        return self.random.uniform(minimum, maximum)

    def jitter(self, value: float, amount: float) -> float:
        return value * (1 + self.uniform(-amount, amount))


def variation(seed: str | int) -> Variation:
    return Variation(seed)


def current_random() -> Random:
    active = _CURRENT_VARIATION.get()
    return active.random if active else Random(0)


class Bundle(Group):
    def __init__(
        self,
        spine: Path | Polyline,
        *,
        count: int,
        spread: float,
        jitter: float = 0.0,
        seed: str | int = 0,
        id: str = "bundle",
        **kwargs: Any,
    ) -> None:
        super().__init__(id=id, **kwargs)
        self.spine = spine
        self.count = count
        self.spread = spread
        self.jitter = jitter
        self.seed = str(seed)
        self.generate()

    def generate(self) -> Bundle:
        self.children.clear()
        with variation(self.seed) as varied:
            for index in range(self.count):
                position = 0 if self.count == 1 else index / (self.count - 1) - 0.5
                offset = position * self.spread + varied.uniform(
                    -self.jitter * self.spread,
                    self.jitter * self.spread,
                )
                if isinstance(self.spine, Path):
                    child = self.spine.offset(
                        offset,
                        id=f"strand_{index:03d}",
                    )
                else:
                    child = Polyline(
                        [
                            point
                            + _polyline_normal(self.spine.points, point_index) * offset
                            for point_index, point in enumerate(self.spine.points)
                        ],
                        id=f"strand_{index:03d}",
                    )
                child.tags.update({"bundle", "strand"})
                self.add(child)
        return self

    def apply(self, modifier: Any) -> Bundle:
        for child in self.children:
            child.apply(deepcopy(modifier))
        return self


def repeat_along(
    template: Node | Callable[[int, Point], Node],
    path: Path | Polyline,
    *,
    count: int,
    id: str = "repeat",
) -> Group:
    group = Group(id=id, tags={"procedural", "repeat"})
    for index in range(count):
        t = index / max(count - 1, 1)
        point = path.point_at(t)
        node = _instantiate(template, index, point)
        node.move_to(point)
        group.add(node)
    return group


def scatter_inside(
    template: Node | Callable[[int, Point], Node],
    region: Node,
    *,
    count: int | None = None,
    density: float | None = None,
    seed: str | int = 0,
    variation: float = 0.0,
    id: str = "scatter",
) -> Group:
    polygon = as_polygon(region)
    bounds = region.bounds
    total = (
        count
        if count is not None
        else max(1, int(bounds.area * (density or 0.01) / 100))
    )
    group = Group(id=id, tags={"procedural", "scatter"})
    with globals()["variation"](seed) as varied:
        attempts = 0
        while len(group.children) < total and attempts < total * 100:
            attempts += 1
            point = Point(
                varied.uniform(bounds.left, bounds.right),
                varied.uniform(bounds.top, bounds.bottom),
            )
            if not point_in_polygon(point, polygon):
                continue
            node = _instantiate(template, len(group.children), point)
            node.move_to(point)
            if variation:
                scale = varied.jitter(1, variation)
                node.scale(scale)
                node.rotate(varied.uniform(-variation * 180, variation * 180))
            group.add(node)
    return group


def grid_inside(
    template: Node | Callable[[int, Point], Node],
    region: Node,
    *,
    spacing: tuple[float, float],
    id: str = "grid",
) -> Group:
    polygon = as_polygon(region)
    bounds = region.bounds
    group = Group(id=id, tags={"procedural", "grid"})
    index = 0
    y = bounds.top + spacing[1] / 2
    while y <= bounds.bottom:
        x = bounds.left + spacing[0] / 2
        while x <= bounds.right:
            point = Point(x, y)
            if point_in_polygon(point, polygon):
                node = _instantiate(template, index, point)
                node.move_to(point)
                group.add(node)
                index += 1
            x += spacing[0]
        y += spacing[1]
    return group


def radial_repeat(
    template: Node | Callable[[int, Point], Node],
    *,
    center: Point | tuple[float, float],
    radius: float,
    count: int,
    rotate_items: bool = True,
    id: str = "radial",
) -> Group:
    center_point = Point.coerce(center)
    group = Group(id=id, tags={"procedural", "radial"})
    for index in range(count):
        angle = 2 * pi * index / count
        point = center_point + Point(cos(angle) * radius, sin(angle) * radius)
        node = _instantiate(template, index, point)
        node.move_to(point)
        if rotate_items:
            node.rotate(angle * 180 / pi + 90)
        group.add(node)
    return group


def follow_contour(
    template: Node | Callable[[int, Point], Node],
    contour: Path | Polyline,
    *,
    count: int,
    id: str = "contour_repeat",
) -> Group:
    return repeat_along(template, contour, count=count, id=id)


def alternate(
    templates: Iterable[Node | Callable[[int, Point], Node]],
    path: Path | Polyline,
    *,
    count: int,
    id: str = "alternate",
) -> Group:
    choices = list(templates)
    return repeat_along(
        lambda index, point: _instantiate(choices[index % len(choices)], index, point),
        path,
        count=count,
        id=id,
    )


def cluster(
    template: Node | Callable[[int, Point], Node],
    *,
    center: Point | tuple[float, float],
    count: int,
    radius: float,
    seed: str | int = 0,
    id: str = "cluster",
) -> Group:
    center_point = Point.coerce(center)
    region = Polygon(
        [
            center_point
            + Point(
                cos(2 * pi * index / 32) * radius, sin(2 * pi * index / 32) * radius
            )
            for index in range(32)
        ],
        id="_cluster_region",
    )
    return scatter_inside(template, region, count=count, seed=seed, id=id)


def _instantiate(
    template: Node | Callable[[int, Point], Node],
    index: int,
    point: Point,
) -> Node:
    if callable(template) and not isinstance(template, Node):
        node = template(index, point)
    else:
        node = _clone_node(template)
        node.id = f"{template.id}_{index:03d}"
    return node


def _clone_node(node: Node) -> Node:
    scene = node.scene
    parent = node.parent
    node.scene = None
    node.parent = None
    try:
        clone = deepcopy(node)
    finally:
        node.scene = scene
        node.parent = parent
    clone.scene = None
    clone.parent = None
    return clone


def _polyline_normal(points: list[Point], index: int) -> Point:
    before = points[max(0, index - 1)]
    after = points[min(len(points) - 1, index + 1)]
    return (after - before).perpendicular().normalized()
