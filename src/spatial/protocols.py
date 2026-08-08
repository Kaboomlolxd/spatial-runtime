"""Structural interfaces shared by runtime services.

The concrete :class:`spatial.scene.Scene` remains the public façade. Internal
renderers, constraints, nodes, and inspectors depend on this structural
contract so those services do not create type/import cycles through
``scene.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, TypeVar

if TYPE_CHECKING:
    from .constraints import ConstraintEngine
    from .geometry import Point
    from .node import Group, Node
    from .relationships import Relation
    from .style import StyleSheet

NodeType = TypeVar("NodeType", bound="Node")


class SceneProtocol(Protocol):
    """The scene behavior consumed by geometry and presentation services."""

    id: str
    width: float
    height: float
    root: Group
    constraints: ConstraintEngine
    relations: list[Relation]
    styles: StyleSheet
    _index: dict[str, Node]
    _render_cache: dict[tuple[str, str], tuple[str, Any]]

    @property
    def nodes(self) -> list[Node]: ...

    def __getitem__(self, node_id: str) -> Node: ...

    def __contains__(self, node_id: str) -> bool: ...

    def resolve_anchor(self, reference: str) -> tuple[Node, Point]: ...

    def find(
        self,
        *,
        tag: str | None = None,
        type: type[NodeType] | None = None,
        inside: str | None = None,
        overlapping: str | None = None,
        near: str | None = None,
        radius: float | None = None,
        role: str | None = None,
        name_contains: str | None = None,
    ) -> list[NodeType]: ...

    def measure(
        self,
        kind: str,
        first: str,
        second: str | None = None,
    ) -> float: ...

    def add(
        self,
        node: NodeType,
        *,
        id: str | None = None,
        parent: str | Group | None = None,
    ) -> NodeType: ...

    def remove(self, node_id: str) -> Node: ...

    def rebuild_index(self) -> None: ...

    def relate(
        self,
        kind: str,
        source: str,
        target: str | tuple[str, ...],
        **parameters: Any,
    ) -> Relation: ...

    def edit(self, label: str, *, allow_invalid: bool = False) -> Any: ...

    def render_canvas(self) -> dict[str, Any]: ...
