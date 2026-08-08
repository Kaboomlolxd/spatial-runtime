from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from math import atan2, cos, degrees, radians, sin

from .geometry import Bounds, Point
from .node import Group
from .primitives import Line


@dataclass(slots=True)
class Joint:
    name: str
    point: Point
    fixed: bool = False


@dataclass(slots=True)
class Bone:
    start: str
    end: str
    length: float
    angle: float


class Skeleton(Group):
    """A semantic joint/bone graph with deterministic forward kinematics."""

    def __init__(self, id: str, **kwargs: object) -> None:
        kwargs.setdefault("guide", True)
        kwargs.setdefault("role", "guide")
        super().__init__(id=id, **kwargs)
        self.joints: dict[str, Joint] = {}
        self.bones: list[Bone] = []

    @property
    def bounds(self) -> Bounds:
        return Bounds.around(joint.point for joint in self.joints.values())

    def joint(
        self,
        name: str,
        point: Point | tuple[float, float] | None = None,
        *,
        fixed: bool = False,
    ) -> Joint:
        if name in self.joints:
            if point is not None:
                self.joints[name].point = Point.coerce(point)
            return self.joints[name]
        resolved = Point.coerce(point or (0, 0))
        joint = Joint(name, resolved, fixed)
        self.joints[name] = joint
        self.anchor(name, resolved)
        return joint

    def connect(
        self,
        start: str,
        end: str,
        *,
        length: float | None = None,
        angle: float | None = None,
    ) -> Bone:
        if start not in self.joints:
            raise KeyError(f"Unknown skeleton joint {start!r}")
        start_point = self.joints[start].point
        if end not in self.joints:
            direction = radians(angle or 0)
            resolved_length = length or 1.0
            self.joint(
                end,
                start_point
                + Point(
                    cos(direction) * resolved_length, sin(direction) * resolved_length
                ),
            )
        end_point = self.joints[end].point
        vector = end_point - start_point
        resolved_length = length if length is not None else vector.length
        resolved_angle = (
            angle if angle is not None else degrees(atan2(vector.y, vector.x))
        )
        if length is not None or angle is not None:
            direction = radians(resolved_angle)
            end_point = start_point + Point(
                cos(direction) * resolved_length,
                sin(direction) * resolved_length,
            )
            self.joints[end].point = end_point
            self.anchor(end, end_point)
        bone = Bone(start, end, resolved_length, resolved_angle)
        self.bones.append(bone)
        self._sync_guides()
        return bone

    def chain(self, *names: str) -> list[Point]:
        return [self.joints[name].point for name in names]

    def pose(
        self,
        joint: str,
        *,
        angle: float | None = None,
        point: Point | tuple[float, float] | None = None,
    ) -> Skeleton:
        if point is not None:
            self.joints[joint].point = Point.coerce(point)
        if angle is not None:
            for bone in self.bones:
                if bone.start == joint:
                    bone.angle = angle
        self.solve()
        return self

    def solve(self) -> Skeleton:
        resolved = {name for name, joint in self.joints.items() if joint.fixed}
        if not resolved and self.joints:
            resolved.add(next(iter(self.joints)))
        pending = list(self.bones)
        while pending:
            progress = False
            for bone in list(pending):
                if bone.start not in resolved:
                    continue
                start = self.joints[bone.start].point
                direction = radians(bone.angle)
                if not self.joints[bone.end].fixed:
                    self.joints[bone.end].point = start + Point(
                        cos(direction) * bone.length,
                        sin(direction) * bone.length,
                    )
                resolved.add(bone.end)
                pending.remove(bone)
                progress = True
            if not progress:
                break
        self._sync_guides()
        return self

    def _sync_guides(self) -> None:
        self.children.clear()
        for index, bone in enumerate(self.bones):
            line = Line(
                self.joints[bone.start].point,
                self.joints[bone.end].point,
                id=f"bone_{index:02d}",
                guide=True,
                role="guide",
                tags={"skeleton", "bone"},
                style={"stroke": "#45c2e8", "stroke_dasharray": "4 3"},
            )
            line.parent = self
            line.scene = self.scene
            self.children.append(line)
        self._anchors = {name: joint.point for name, joint in self.joints.items()}

    def _translate_geometry(self, dx: float, dy: float) -> None:
        delta = Point(dx, dy)
        for joint in self.joints.values():
            joint.point = joint.point + delta
        self._sync_guides()

    def _scale_geometry(self, sx: float, sy: float, pivot: Point) -> None:
        for joint in self.joints.values():
            joint.point = Point(
                pivot.x + (joint.point.x - pivot.x) * sx,
                pivot.y + (joint.point.y - pivot.y) * sy,
            )
        for bone in self.bones:
            vector = self.joints[bone.end].point - self.joints[bone.start].point
            bone.length = vector.length
            bone.angle = degrees(atan2(vector.y, vector.x))
        self._sync_guides()

    def _rotate_geometry(self, degrees_value: float, pivot: Point) -> None:
        for joint in self.joints.values():
            joint.point = joint.point.rotated(degrees_value, pivot)
        for bone in self.bones:
            bone.angle += degrees_value
        self._sync_guides()

    def geometry_dict(self) -> dict[str, object]:
        return {
            "joints": {
                name: {
                    "point": joint.point.as_tuple(),
                    "fixed": joint.fixed,
                }
                for name, joint in self.joints.items()
            },
            "bones": [
                {
                    "start": bone.start,
                    "end": bone.end,
                    "length": bone.length,
                    "angle": bone.angle,
                }
                for bone in self.bones
            ],
        }


def skeleton_from_points(
    points: Iterable[Point | tuple[float, float]],
    *,
    id: str = "skeleton",
) -> Skeleton:
    skeleton = Skeleton(id)
    names = []
    for index, point in enumerate(points):
        name = f"joint_{index:02d}"
        skeleton.joint(name, point, fixed=index == 0)
        names.append(name)
    for first, second in zip(names, names[1:], strict=False):
        skeleton.connect(first, second)
    return skeleton
