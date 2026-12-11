from __future__ import annotations

from typing import Any

from .geometry import Bounds
from .node import Group, Node
from .primitives import Rect
from .protocols import SceneProtocol


def composition_report(scene: SceneProtocol) -> dict[str, Any]:
    """Return measurable, advisory feedback for a 2D composition.

    A focal subject is opt-in: tag a node or group ``focal`` or set its
    ``composition_role`` metadata to ``focal``. These hints never affect scene
    validation or edit acceptance.
    """
    canvas = Bounds(0, 0, scene.width, scene.height)
    leaves = [
        node
        for node in scene.nodes
        if not isinstance(node, Group) and node.visible and not node.guide
    ]
    foreground = [node for node in leaves if not _is_background(node, canvas)]
    focus_nodes = [
        node
        for node in scene.nodes
        if node.visible and not node.guide and _has_role(node, "focal")
    ]
    # A tagged group owns its children, so including both would overstate the
    # number of focal subjects even though their union bounds are the same.
    focus_ids = {node.full_id for node in focus_nodes}
    focus_nodes = [
        node
        for node in focus_nodes
        if not any(
            node.full_id.startswith(f"{ancestor}.")
            for ancestor in focus_ids
            if ancestor != node.full_id
        )
    ]
    foreground_bounds = _union_bounds(foreground)
    focal_bounds = _union_bounds(focus_nodes)
    palette = sorted(
        {
            str(node.style.get("fill"))
            for node in foreground
            if node.style.get("fill") not in (None, "none", "transparent")
        }
    )
    stroke_widths = sorted(
        {
            float(node.style["stroke_width"])
            for node in foreground
            if node.style.get("stroke") not in (None, "none", "transparent")
            and isinstance(node.style.get("stroke_width"), (int, float))
        }
    )
    hints: list[dict[str, str | None]] = []
    if not foreground:
        hints.append(
            _hint("empty", "No visible foreground shapes were found.", None)
        )
    if not focus_nodes and foreground:
        hints.append(
            _hint(
                "mark_focal",
                "Tag the main subject or its group 'focal' to check its scale and margins.",
                None,
            )
        )
    if focal_bounds is not None:
        width_ratio = focal_bounds.width / scene.width
        height_ratio = focal_bounds.height / scene.height
        if width_ratio < 0.35 and height_ratio < 0.35:
            hints.append(
                _hint(
                    "small_focal",
                    "The focal subject occupies less than 35% of both canvas dimensions. Check its readability at thumbnail size.",
                    focus_nodes[0].full_id if len(focus_nodes) == 1 else None,
                )
            )
        margins = _margins(focal_bounds, scene.width, scene.height)
        if min(margins.values()) < 0.03:
            hints.append(
                _hint(
                    "tight_focal_margin",
                    "The focal subject is within 3% of a canvas edge. Check for accidental clipping or cramped framing.",
                    focus_nodes[0].full_id if len(focus_nodes) == 1 else None,
                )
            )
    return {
        "canvas": {"width": scene.width, "height": scene.height},
        "foreground": _region(foreground_bounds, scene.width, scene.height),
        "focal_ids": [node.full_id for node in focus_nodes],
        "focal": _region(focal_bounds, scene.width, scene.height),
        "palette": palette,
        "stroke_widths": stroke_widths,
        "hints": hints,
    }


def _has_role(node: Node, role: str) -> bool:
    return role in node.tags or node.metadata.get("composition_role") == role


def _is_background(node: Node, canvas: Bounds) -> bool:
    if _has_role(node, "background"):
        return True
    return (
        isinstance(node, Rect)
        and node.bounds.width >= canvas.width * 0.98
        and node.bounds.height >= canvas.height * 0.98
        and node.style.get("fill") not in (None, "none", "transparent")
    )


def _union_bounds(nodes: list[Node]) -> Bounds | None:
    bounds_list: list[Bounds] = []
    for node in nodes:
        if isinstance(node, Group):
            bounds_list.extend(
                child.bounds
                for child in node.descendants()
                if not isinstance(child, Group) and child.visible and not child.guide
            )
        else:
            bounds_list.append(node.bounds)
    if not bounds_list:
        return None
    bounds = bounds_list[0]
    for item in bounds_list[1:]:
        bounds = bounds.union(item)
    return bounds


def _margins(bounds: Bounds, width: float, height: float) -> dict[str, float]:
    return {
        "left": round(bounds.left / width, 4),
        "top": round(bounds.top / height, 4),
        "right": round((width - bounds.right) / width, 4),
        "bottom": round((height - bounds.bottom) / height, 4),
    }


def _region(bounds: Bounds | None, width: float, height: float) -> dict[str, Any] | None:
    if bounds is None:
        return None
    return {
        "bounds": list(bounds.as_tuple()),
        "width_ratio": round(bounds.width / width, 4),
        "height_ratio": round(bounds.height / height, 4),
        "margins": _margins(bounds, width, height),
    }


def _hint(code: str, message: str, target: str | None) -> dict[str, str | None]:
    return {"code": code, "message": message, "target": target}
