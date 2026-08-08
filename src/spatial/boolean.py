from __future__ import annotations

from .geometry import Point, clip_convex
from .node import Node
from .primitives import CompoundRegion, Polygon, as_polygon


def union(first: Node, second: Node, *, id: str | None = None) -> CompoundRegion:
    return _compound(first, second, "union", (True, True), id)


def subtract(first: Node, second: Node, *, id: str | None = None) -> CompoundRegion:
    return _compound(first, second, "subtract", (True, False), id)


def xor(first: Node, second: Node, *, id: str | None = None) -> CompoundRegion:
    region = _compound(first, second, "xor", (True, True), id)
    region.style["fill_rule"] = "evenodd"
    return region


def intersect(first: Node, second: Node, *, id: str | None = None) -> Polygon:
    points = clip_convex(as_polygon(first), as_polygon(second))
    if len(points) < 3:
        center = first.bounds.intersection(second.bounds)
        point = center.center if center else Point(0, 0)
        points = [point, point, point]
    result = Polygon(
        points,
        id=id or f"{first.id}_intersect_{second.id}",
        tags=first.tags | second.tags,
        style=_merged_style(first, second),
        metadata=_metadata(first, second, "intersect"),
    )
    return result


def _compound(
    first: Node,
    second: Node,
    operation: str,
    additive: tuple[bool, bool],
    id: str | None,
) -> CompoundRegion:
    return CompoundRegion(
        [
            (as_polygon(first), additive[0]),
            (as_polygon(second), additive[1]),
        ],
        id=id or f"{first.id}_{operation}_{second.id}",
        operation=operation,
        tags=first.tags | second.tags,
        style=_merged_style(first, second),
        metadata=_metadata(first, second, operation),
    )


def _merged_style(first: Node, second: Node) -> dict[str, object]:
    return dict(second.style) | dict(first.style)


def _metadata(first: Node, second: Node, operation: str) -> dict[str, object]:
    return {
        **second.metadata,
        **first.metadata,
        "boolean_operation": operation,
        "boolean_sources": [first.full_id, second.full_id],
    }
