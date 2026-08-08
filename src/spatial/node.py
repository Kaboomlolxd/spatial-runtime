from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any

from .geometry import Bounds, Frame, Point

if TYPE_CHECKING:
    from .protocols import SceneProtocol


@dataclass(slots=True)
class Handle:
    name: str
    kind: str
    value: Any
    _setter: Callable[[Any], Any]

    def set(self, value: Any) -> Handle:
        self._setter(value)
        self.value = value
        return self

    def move(self, dx: float = 0, dy: float = 0) -> Handle:
        if not isinstance(self.value, Point):
            raise TypeError(f"Handle {self.name!r} is not positional")
        return self.set(self.value + Point(dx, dy))


class Node(ABC):
    """Persistent semantic entity in a scene graph."""

    def __init__(
        self,
        *,
        id: str,
        tags: set[str] | None = None,
        frame: Frame | None = None,
        style: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        z: float = 0,
        visible: bool = True,
        guide: bool = False,
        role: str = "normal",
        dependencies: set[str] | None = None,
    ) -> None:
        if not id or id.startswith(".") or id.endswith("."):
            raise ValueError("Node id must be a non-empty semantic name")
        if "." in id:
            raise ValueError(
                "Node local id cannot contain '.', use Scene.add(parent=...)"
            )
        self.id = id
        self.tags = set(tags or ())
        self.frame = frame
        self.style = dict(style or {})
        self.metadata = dict(metadata or {})
        self.z = z
        self.visible = visible
        self.guide = guide
        if role not in {"normal", "structural", "detail", "guide"}:
            raise ValueError("role must be normal, structural, detail, or guide")
        self.role = "guide" if guide else role
        self.dependencies = set(dependencies or ())
        self.parent: Group | None = None
        self.scene: SceneProtocol | None = None
        self._anchors: dict[str, Point] = {}

    @property
    def full_id(self) -> str:
        if self.parent is None or self.parent.parent is None:
            return self.id
        return f"{self.parent.full_id}.{self.id}"

    @property
    @abstractmethod
    def bounds(self) -> Bounds:
        raise NotImplementedError

    @property
    def center(self) -> Point:
        return self.bounds.center

    def anchor(
        self,
        name: str,
        point: Point | tuple[float, float] | None = None,
    ) -> Point | Node:
        """Get an anchor, or define one when ``point`` is supplied."""
        if point is not None:
            self._anchors[name] = Point.coerce(point)
            return self
        if name in self._anchors:
            return self._anchors[name]
        return self.bounds.anchor(name)

    def anchors(self) -> dict[str, Point]:
        automatic = {
            name: self.bounds.anchor(name)
            for name in (
                "center",
                "top",
                "bottom",
                "left",
                "right",
                "top_left",
                "top_right",
                "bottom_left",
                "bottom_right",
            )
        }
        return automatic | self._anchors

    def move(self, dx: float = 0, dy: float = 0) -> Node:
        self._translate_geometry(dx, dy)
        self._anchors = {
            name: Point(point.x + dx, point.y + dy)
            for name, point in self._anchors.items()
        }
        if self.frame is not None:
            self.frame = self.frame.translated(dx, dy)
        return self

    def move_to(
        self, point: Point | tuple[float, float], *, anchor: str = "center"
    ) -> Node:
        target = Point.coerce(point)
        current = self.anchor(anchor)
        assert isinstance(current, Point)
        return self.move(target.x - current.x, target.y - current.y)

    def scale(
        self,
        sx: float,
        sy: float | None = None,
        *,
        pivot: Point | tuple[float, float] | str = "center",
    ) -> Node:
        sy = sx if sy is None else sy
        pivot_point = self._resolve_pivot(pivot)
        self._scale_geometry(sx, sy, pivot_point)
        self._anchors = {
            name: Point(
                pivot_point.x + (point.x - pivot_point.x) * sx,
                pivot_point.y + (point.y - pivot_point.y) * sy,
            )
            for name, point in self._anchors.items()
        }
        if self.frame:
            center = Point(
                pivot_point.x + (self.frame.center.x - pivot_point.x) * sx,
                pivot_point.y + (self.frame.center.y - pivot_point.y) * sy,
            )
            self.frame = Frame(
                center,
                abs(self.frame.width * sx),
                abs(self.frame.height * sy),
                self.frame.rotation,
                self.frame.parent,
            )
        return self

    def rotate(
        self,
        degrees: float,
        *,
        pivot: Point | tuple[float, float] | str = "center",
    ) -> Node:
        pivot_point = self._resolve_pivot(pivot)
        self._rotate_geometry(degrees, pivot_point)
        self._anchors = {
            name: point.rotated(degrees, pivot_point)
            for name, point in self._anchors.items()
        }
        if self.frame:
            self.frame = Frame(
                self.frame.center.rotated(degrees, pivot_point),
                self.frame.width,
                self.frame.height,
                self.frame.rotation + degrees,
                self.frame.parent,
            )
        return self

    def stretch(self, *, axis: str, amount: float) -> Node:
        return self.scale(amount if axis == "x" else 1, amount if axis == "y" else 1)

    def squash(self, *, axis: str, amount: float) -> Node:
        return self.stretch(axis=axis, amount=amount)

    def set_occlusion(
        self,
        *,
        may_cover: Iterable[str] = (),
        must_not_cover: Iterable[str] = (),
    ) -> Node:
        self.metadata["may_cover"] = list(may_cover)
        self.metadata["must_not_cover"] = list(must_not_cover)
        return self

    def set_lod(
        self,
        *,
        summary: str | None = None,
        normal: dict[str, Any] | None = None,
        full: dict[str, Any] | None = None,
    ) -> Node:
        lod = self.metadata.setdefault("lod", {})
        if summary is not None:
            lod["summary"] = summary
        if normal is not None:
            lod["normal"] = normal
        if full is not None:
            lod["full"] = full
        return self

    def semantic_style(self, **intents: Any) -> Node:
        from .style import DEFAULT_STYLES

        self.style.update(DEFAULT_STYLES.resolve(**intents))
        self.metadata.setdefault("semantic_style", {}).update(intents)
        return self

    def apply(self, modifier: Any) -> Node:
        modifier.apply(self)
        return self

    def bend(self, *, angle: float, pivot: str | Point = "bottom") -> Node:
        from .modifiers import Bend

        return self.apply(Bend(angle=angle, pivot=pivot))

    def warp(self, **parameters: float) -> Node:
        from .modifiers import Warp

        return self.apply(Warp(**parameters))

    def cage(self, *, rows: int = 3, cols: int = 3) -> Any:
        from .modifiers import Cage

        return Cage(self, rows=rows, cols=cols)

    def union(self, other: Node, *, id: str | None = None) -> Node:
        from .boolean import union

        return union(self, other, id=id)

    def subtract(self, other: Node, *, id: str | None = None) -> Node:
        from .boolean import subtract

        return subtract(self, other, id=id)

    def intersection(self, other: Node, *, id: str | None = None) -> Node:
        from .boolean import intersect

        return intersect(self, other, id=id)

    def xor(self, other: Node, *, id: str | None = None) -> Node:
        from .boolean import xor

        return xor(self, other, id=id)

    def __or__(self, other: Node) -> Node:
        return self.union(other)

    def __sub__(self, other: Node) -> Node:
        return self.subtract(other)

    def __and__(self, other: Node) -> Node:
        return self.intersection(other)

    def __xor__(self, other: Node) -> Node:
        return self.xor(other)

    def handles(self) -> dict[str, Handle]:
        handles = {
            name: Handle(
                name,
                "point",
                point,
                partial(self._set_explicit_anchor, name),
            )
            for name, point in self._anchors.items()
        }
        handles.update(self._semantic_handles())
        return handles

    def _set_explicit_anchor(self, name: str, value: Any) -> None:
        self.anchor(name, Point.coerce(value))

    def edit_handles(self, **changes: Any) -> Node:
        available = self.handles()
        for name, value in changes.items():
            if name not in available:
                raise KeyError(f"No editable handle {name!r} on {self.full_id}")
            available[name].set(value)
        return self

    def _semantic_handles(self) -> dict[str, Handle]:
        return {}

    def _resolve_pivot(self, pivot: Point | tuple[float, float] | str) -> Point:
        if isinstance(pivot, str):
            point = self.anchor(pivot)
            assert isinstance(point, Point)
            return point
        return Point.coerce(pivot)

    @abstractmethod
    def _translate_geometry(self, dx: float, dy: float) -> None:
        raise NotImplementedError

    @abstractmethod
    def _scale_geometry(self, sx: float, sy: float, pivot: Point) -> None:
        raise NotImplementedError

    @abstractmethod
    def _rotate_geometry(self, degrees: float, pivot: Point) -> None:
        raise NotImplementedError

    def walk(self, *, include_self: bool = True) -> Iterator[Node]:
        if include_self:
            yield self

    def descendants(self) -> Iterator[Node]:
        return self.walk(include_self=False)

    def to_dict(self, *, recursive: bool = True) -> dict[str, Any]:
        data: dict[str, Any] = {
            "type": type(self).__name__,
            "id": self.id,
            "full_id": self.full_id,
            "tags": sorted(self.tags),
            "bounds": self.bounds.as_tuple(),
            "anchors": {
                name: point.as_tuple() for name, point in sorted(self._anchors.items())
            },
            "frame": self.frame.as_dict() if self.frame else None,
            "style": dict(self.style),
            "metadata": dict(self.metadata),
            "z": self.z,
            "visible": self.visible,
            "guide": self.guide,
            "role": self.role,
            "dependencies": sorted(self.dependencies),
        }
        data["geometry"] = self.geometry_dict()
        if recursive and isinstance(self, Group):
            data["children"] = [
                child.to_dict(recursive=True) for child in self.children
            ]
        return data

    def geometry_dict(self) -> dict[str, Any]:
        return {}

    def __repr__(self) -> str:
        return f"{type(self).__name__}(id={self.full_id!r})"


class Group(Node):
    """A semantic container whose bounds are derived from its children or frame."""

    def __init__(self, *, id: str, **kwargs: Any) -> None:
        super().__init__(id=id, **kwargs)
        self.children: list[Node] = []

    @property
    def bounds(self) -> Bounds:
        visible_children = [
            child for child in self.children if child.visible or child.guide
        ]
        if visible_children:
            result = visible_children[0].bounds
            for child in visible_children[1:]:
                result = result.union(child.bounds)
            return result
        if self.frame:
            return self.frame.bounds
        return Bounds(0, 0, 0, 0)

    def add(self, node: Node) -> Node:
        if any(child.id == node.id for child in self.children):
            raise ValueError(f"Duplicate child id {node.id!r} under {self.full_id!r}")
        if node.parent is not None:
            raise ValueError(f"{node!r} already has a parent")
        node.parent = self
        node.scene = self.scene
        self.children.append(node)
        return node

    def remove(self, node: Node) -> None:
        self.children.remove(node)
        node.parent = None
        node.scene = None

    def _translate_geometry(self, dx: float, dy: float) -> None:
        for child in self.children:
            child.move(dx, dy)

    def _scale_geometry(self, sx: float, sy: float, pivot: Point) -> None:
        for child in self.children:
            child.scale(sx, sy, pivot=pivot)

    def _rotate_geometry(self, degrees: float, pivot: Point) -> None:
        for child in self.children:
            child.rotate(degrees, pivot=pivot)

    def walk(self, *, include_self: bool = True) -> Iterator[Node]:
        if include_self:
            yield self
        for child in self.children:
            yield from child.walk()
