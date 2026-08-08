from __future__ import annotations

from dataclasses import dataclass
from math import cos, radians, sin

from .geometry import Bounds, Point
from .node import Group
from .primitives import Line, Polygon


@dataclass(slots=True)
class _GrammarState:
    split_angle: float = 28
    shrink_factor: float = 0.72
    depth: int = 1
    branches: int = 2


class Grammar:
    """Small deterministic recursive shape grammar."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.state = _GrammarState()

    def split(self, *, angle: float, branches: int = 2) -> Grammar:
        self.state.split_angle = angle
        self.state.branches = branches
        return self

    def shrink(self, factor: float) -> Grammar:
        self.state.shrink_factor = factor
        return self

    def repeat(self, *, depth: int) -> Grammar:
        self.state.depth = depth
        return self

    def generate(
        self,
        *,
        start: Point | tuple[float, float],
        length: float,
        angle: float = -90,
        id: str | None = None,
    ) -> Group:
        group = Group(id=id or self.name, tags={"grammar", self.name})
        self._grow(group, Point.coerce(start), length, angle, self.state.depth, [0])
        return group

    def _grow(
        self,
        group: Group,
        start: Point,
        length: float,
        angle: float,
        depth: int,
        counter: list[int],
    ) -> None:
        direction = radians(angle)
        end = start + Point(cos(direction) * length, sin(direction) * length)
        line = Line(
            start,
            end,
            id=f"segment_{counter[0]:04d}",
            tags={"grammar", "segment"},
        )
        counter[0] += 1
        group.add(line)
        if depth <= 1:
            return
        offsets = [
            (index - (self.state.branches - 1) / 2) * self.state.split_angle
            for index in range(self.state.branches)
        ]
        for offset in offsets:
            self._grow(
                group,
                end,
                length * self.state.shrink_factor,
                angle + offset,
                depth - 1,
                counter,
            )


class Pattern:
    def __init__(self) -> None:
        self.rows = 1
        self.columns = 1
        self.alternate_offset = 0.0
        self.target_surface: str | None = None

    def repeat_rows(self, rows: int = 4, columns: int = 4) -> Pattern:
        self.rows = rows
        self.columns = columns
        return self

    def offset_alternate_rows(self, amount: float) -> Pattern:
        self.alternate_offset = amount
        return self

    def follow_surface(self, target: str) -> Pattern:
        self.target_surface = target
        return self

    def generate(
        self,
        bounds: Bounds,
        *,
        cell_size: tuple[float, float],
        id: str = "pattern",
    ) -> Group:
        group = Group(id=id, tags={"pattern"})
        width, height = cell_size
        for row in range(self.rows):
            offset = width * self.alternate_offset if row % 2 else 0
            for column in range(self.columns):
                x = bounds.left + column * width + offset
                y = bounds.top + row * height
                tile = Polygon(
                    [
                        (x, y),
                        (x + width, y),
                        (x + width, y + height),
                        (x, y + height),
                    ],
                    id=f"tile_{row:02d}_{column:02d}",
                    tags={"pattern", "tile"},
                )
                group.add(tile)
        group.metadata["target_surface"] = self.target_surface
        return group
