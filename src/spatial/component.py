from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from copy import deepcopy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, TypeVar

from .geometry import Point
from .node import Group, Node
from .procedural import current_random

if TYPE_CHECKING:
    from .protocols import SceneProtocol


@dataclass(frozen=True, slots=True)
class LayerSpec:
    name: str
    z: float
    depends_on: tuple[str, ...]


def layer(
    function: Callable[..., Any] | None = None,
    *,
    z: float = 0,
    depends_on: tuple[str, ...] | list[str] = (),
) -> Callable[..., Any]:
    """Mark a component method as a generative layer."""

    def decorate(method: Callable[..., Any]) -> Callable[..., Any]:
        method.__spatial_layer__ = LayerSpec(method.__name__, z, tuple(depends_on))  # type: ignore[attr-defined]
        return method

    return decorate(function) if function is not None else decorate


T = TypeVar("T", bound=type)


def component(cls: T) -> T:
    """Semantic marker for component classes."""
    cls.__spatial_component__ = True  # type: ignore[attr-defined]
    return cls


class SceneContext:
    """Consistent execution context passed to functional layers."""

    def __init__(self, component: Component, scene: SceneProtocol | None) -> None:
        self.component = component
        self.scene = scene
        self.parent = component.parent
        self.frame = component.frame
        self.guides = _GuideAdder(component)
        self.anchors = component.anchors
        self.constraints = scene.constraints if scene else None
        self.style = scene.styles if scene else None
        self.random = current_random()

    def add(self, node: Node) -> Node:
        return self.component.add(node)

    def get(self, node_id: str) -> Node:
        if self.scene is None:
            raise RuntimeError("Component is not attached to a scene")
        return self.scene[node_id]

    def relative(self, amount: float, dimension: str = "width") -> float:
        if self.frame is None:
            raise RuntimeError("relative() requires a component frame")
        return amount * (
            self.frame.width if dimension.endswith("width") else self.frame.height
        )

    def query(self, **predicates: Any) -> list[Node]:
        if self.scene is None:
            return []
        return self.scene.find(**predicates)

    def measure(self, kind: str, first: str, second: str | None = None) -> float:
        if self.scene is None:
            raise RuntimeError("Component is not attached to a scene")
        return self.scene.measure(kind, first, second)

    def symmetry_x(self, axis: float | None = None) -> _SymmetryContext:
        resolved = (
            axis
            if axis is not None
            else self.frame.center.x
            if self.frame
            else self.component.center.x
        )
        return _SymmetryContext(self.component, resolved)

    def add_symmetric(
        self,
        node: Node,
        *,
        left_id: str,
        right_id: str,
        axis: float | None = None,
    ) -> tuple[Node, Node]:
        with self.symmetry_x(axis) as symmetry:
            return symmetry.add(node, left_id=left_id, right_id=right_id)


class _GuideAdder:
    def __init__(self, component: Component) -> None:
        self.component = component

    def add(self, node: Node) -> Node:
        node.guide = True
        node.visible = False
        return self.component.add(node)


class _SymmetryContext(AbstractContextManager["_SymmetryContext"]):
    def __init__(self, component: Component, axis: float) -> None:
        self.component = component
        self.axis = axis

    def __enter__(self) -> _SymmetryContext:
        return self

    def __exit__(
        self,
        exception_type: Any,
        exception: Any,
        traceback: Any,
    ) -> Literal[False]:
        return False

    def add(
        self,
        node: Node,
        *,
        left_id: str = "left",
        right_id: str = "right",
    ) -> tuple[Node, Node]:
        left = node
        left.id = left_id
        right = _clone_detached(node)
        right.id = right_id
        right.scale(-1, 1, pivot=Point(self.axis, 0))
        self.component.add(left)
        self.component.add(right)
        return left, right


class Component(Group):
    """Reusable persistent semantic geometry with dependency-aware layers."""

    def __init__(self, *, id: str, **kwargs: Any) -> None:
        super().__init__(id=id, **kwargs)
        self._materialized = False
        self._materialized_layers: list[str] = []

    def build(self, ctx: SceneContext) -> None:
        """Override for structural geometry created before decorated layers."""

    def materialize(self, scene: SceneProtocol | None = None) -> Component:
        if self._materialized:
            return self
        context = SceneContext(self, scene)
        self.build(context)
        for spec, method in self._ordered_layers():
            before = len(self.children)
            method(context)
            for child in self.children[before:]:
                role = getattr(method, "__spatial_role__", None)
                for descendant in child.walk():
                    if descendant.z == 0:
                        descendant.z = spec.z
                    if role and descendant.role == "normal":
                        descendant.role = role
            self._materialized_layers.append(spec.name)
        self._materialized = True
        return self

    def _ordered_layers(self) -> list[tuple[LayerSpec, Callable[..., Any]]]:
        layers: dict[str, tuple[LayerSpec, Callable[..., Any]]] = {}
        for name in dir(self):
            method = getattr(self, name)
            spec = getattr(method, "__spatial_layer__", None)
            if spec:
                layers[spec.name] = (spec, method)

        ordered: list[tuple[LayerSpec, Callable[..., Any]]] = []
        remaining = dict(layers)
        resolved: set[str] = set()
        while remaining:
            ready = [
                item
                for item in remaining.values()
                if set(item[0].depends_on) <= resolved
            ]
            if not ready:
                dependencies = {
                    name: spec.depends_on for name, (spec, _) in remaining.items()
                }
                raise ValueError(
                    f"Cyclic or missing layer dependencies: {dependencies}"
                )
            ready.sort(key=lambda item: (item[0].z, item[0].name))
            for spec, method in ready:
                ordered.append((spec, method))
                resolved.add(spec.name)
                remaining.pop(spec.name)
        return ordered

    def geometry_dict(self) -> dict[str, Any]:
        return {
            "component": type(self).__name__,
            "layers": list(self._materialized_layers),
        }


class LayerGroup(Group):
    """A semantic folder for related generated layers."""

    def __init__(self, *, id: str, **kwargs: Any) -> None:
        kwargs.setdefault("tags", {"layer-group"})
        super().__init__(id=id, **kwargs)


class FrozenComponent(Group):
    """Portable snapshot of a materialized Python component.

    Component generator methods live in Python source and are intentionally not
    reconstructed from scene JSON.  A frozen component preserves the semantic
    container, generated children, and provenance of the original class.
    """

    def __init__(
        self,
        *,
        id: str,
        component_class: str,
        layers: list[str] | tuple[str, ...] = (),
        **kwargs: Any,
    ) -> None:
        super().__init__(id=id, **kwargs)
        self.component_class = component_class
        self.layers = list(layers)

    def geometry_dict(self) -> dict[str, Any]:
        return {
            "component_class": self.component_class,
            "layers": list(self.layers),
            "frozen": True,
        }


def structural(function: Callable[..., Any]) -> Callable[..., Any]:
    function.__spatial_role__ = "structural"  # type: ignore[attr-defined]
    return function


def detail(function: Callable[..., Any]) -> Callable[..., Any]:
    function.__spatial_role__ = "detail"  # type: ignore[attr-defined]
    return function


def _clone_detached(node: Node) -> Node:
    parent, scene = node.parent, node.scene
    node.parent = None
    node.scene = None
    try:
        clone = deepcopy(node)
    finally:
        node.parent = parent
        node.scene = scene
    clone.parent = None
    clone.scene = None
    return clone
