from __future__ import annotations

from dataclasses import dataclass

from .geometry import Point
from .node import Group
from .primitives import Line, Polygon


@dataclass(slots=True)
class Perspective:
    horizon_y: float
    left_vp: Point | None = None
    right_vp: Point | None = None
    center_vp: Point | None = None

    @classmethod
    def one_point(
        cls,
        *,
        horizon_y: float,
        vanishing_point: Point | tuple[float, float],
    ) -> Perspective:
        return cls(horizon_y, center_vp=Point.coerce(vanishing_point))

    @classmethod
    def two_point(
        cls,
        *,
        horizon_y: float,
        left_vp: Point | tuple[float, float],
        right_vp: Point | tuple[float, float],
    ) -> Perspective:
        return cls(
            horizon_y,
            left_vp=Point.coerce(left_vp),
            right_vp=Point.coerce(right_vp),
        )

    def toward(
        self,
        point: Point | tuple[float, float],
        *,
        side: str = "center",
        amount: float,
    ) -> Point:
        origin = Point.coerce(point)
        target = {
            "left": self.left_vp,
            "right": self.right_vp,
            "center": self.center_vp,
        }[side]
        if target is None:
            target = self.left_vp or self.right_vp or self.center_vp
        if target is None:
            raise ValueError("Perspective has no vanishing point")
        return origin.lerp(target, amount)

    def snap_line(
        self,
        start: Point | tuple[float, float],
        *,
        side: str,
        amount: float = 0.2,
        id: str = "perspective_line",
    ) -> Line:
        origin = Point.coerce(start)
        return Line(origin, self.toward(origin, side=side, amount=amount), id=id)

    def box(
        self,
        *,
        origin: Point | tuple[float, float],
        width: float,
        depth: float,
        height: float,
        id: str = "box",
    ) -> Group:
        base = Point.coerce(origin)
        front_left = base
        front_right = Point(base.x + width, base.y)
        depth_amount = min(max(depth / 1000, 0.02), 0.8)
        if self.left_vp and self.right_vp:
            back_left = self.toward(front_left, side="right", amount=depth_amount)
            back_right = self.toward(front_right, side="left", amount=depth_amount)
        else:
            back_left = self.toward(front_left, side="center", amount=depth_amount)
            back_right = self.toward(front_right, side="center", amount=depth_amount)
        top_front_left = Point(front_left.x, front_left.y - height)
        top_front_right = Point(front_right.x, front_right.y - height)
        top_back_left = Point(back_left.x, back_left.y - height)
        top_back_right = Point(back_right.x, back_right.y - height)

        group = Group(id=id, tags={"perspective", "box"})
        group.add(
            Polygon(
                [front_left, front_right, top_front_right, top_front_left],
                id="front",
                tags={"face", "front"},
            )
        )
        group.add(
            Polygon(
                [front_right, back_right, top_back_right, top_front_right],
                id="side",
                tags={"face", "side"},
            )
        )
        group.add(
            Polygon(
                [top_front_left, top_front_right, top_back_right, top_back_left],
                id="top",
                tags={"face", "top"},
            )
        )
        return group
