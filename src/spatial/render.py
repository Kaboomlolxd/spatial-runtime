from __future__ import annotations

import json
from copy import deepcopy
from hashlib import sha256
from html import escape
from pathlib import Path as FilePath
from typing import Any

from .node import Group, Node
from .primitives import (
    Circle,
    CompoundRegion,
    Ellipse,
    Line,
    Path,
    Polygon,
    Polyline,
    Rect,
    Text,
)
from .protocols import SceneProtocol


def render_svg(
    scene: SceneProtocol,
    path: str | FilePath | None = None,
    *,
    include_guides: bool = False,
    roles: set[str] | None = None,
    targets: set[str] | None = None,
    view_box: tuple[float, float, float, float] | None = None,
) -> str:
    body: list[str] = []
    for node in _ordered_nodes(scene):
        if not node.visible and not (include_guides and node.guide):
            continue
        if node.guide and not include_guides:
            continue
        if roles is not None and node.role not in roles:
            continue
        if targets is not None and not any(
            node.full_id == target or node.full_id.startswith(f"{target}.")
            for target in targets
        ):
            continue
        element = _cached_element(scene, node)
        if element:
            body.append(element)
    svg = _document(scene, body, view_box=view_box)
    if path is not None:
        _write(path, svg)
    return svg


def render_blueprint(
    scene: SceneProtocol,
    path: str | FilePath | None = None,
) -> str:
    body: list[str] = [
        '<rect width="100%" height="100%" fill="#0b1220"/>',
        '<g opacity=".28">',
    ]
    for node in _ordered_nodes(scene):
        if node.guide or node.visible:
            element = _element(
                node,
                override={"fill": "none", "stroke": "#b7c7e6", "stroke_width": 1},
            )
            if element:
                body.append(element)
    body.append("</g>")

    colors = ("#53d8fb", "#f9c74f", "#f9844a", "#90be6d", "#c77dff")
    for index, node in enumerate(scene.nodes):
        color = colors[index % len(colors)]
        bounds = node.bounds
        body.append(
            f'<rect x="{bounds.left:g}" y="{bounds.top:g}" '
            f'width="{bounds.width:g}" height="{bounds.height:g}" '
            f'fill="none" stroke="{color}" stroke-width=".75" '
            f'stroke-dasharray="4 3"/>'
        )
        body.append(
            f'<text x="{bounds.left + 2:g}" y="{bounds.top - 3:g}" '
            f'fill="{color}" font-size="9" font-family="monospace">'
            f"{escape(node.full_id)}</text>"
        )
        if node.parent and node.parent.parent is not None:
            parent_center = node.parent.bounds.center
            center = node.bounds.center
            body.append(
                f'<line x1="{parent_center.x:g}" y1="{parent_center.y:g}" '
                f'x2="{center.x:g}" y2="{center.y:g}" '
                'stroke="#63728a" stroke-width=".5" stroke-dasharray="2 3"/>'
            )
        for dependency in sorted(node.dependencies):
            if dependency not in scene:
                continue
            target = scene[dependency].center
            center = node.center
            body.append(
                f'<line x1="{center.x:g}" y1="{center.y:g}" '
                f'x2="{target.x:g}" y2="{target.y:g}" '
                'stroke="#ff7aa2" stroke-width=".7" stroke-dasharray="3 2"/>'
            )
        for name, anchor in node._anchors.items():
            body.append(
                f'<circle cx="{anchor.x:g}" cy="{anchor.y:g}" r="2.5" fill="{color}"/>'
            )
            body.append(
                f'<text x="{anchor.x + 4:g}" y="{anchor.y - 4:g}" '
                f'fill="{color}" font-size="8" font-family="monospace">'
                f"@{escape(name)}</text>"
            )
        if node.frame:
            center = node.frame.center
            body.append(
                f'<line x1="{center.x - 10:g}" y1="{center.y:g}" '
                f'x2="{center.x + 10:g}" y2="{center.y:g}" stroke="{color}"/>'
            )
            body.append(
                f'<line x1="{center.x:g}" y1="{center.y - 10:g}" '
                f'x2="{center.x:g}" y2="{center.y + 10:g}" stroke="{color}"/>'
            )
    for relation in getattr(scene, "relations", ()):
        if relation.source not in scene:
            continue
        targets = (
            relation.target
            if isinstance(relation.target, tuple)
            else (relation.target,)
        )
        for target_id in targets:
            if target_id not in scene:
                continue
            start = scene[relation.source].center
            end = scene[target_id].center
            body.append(
                f'<line x1="{start.x:g}" y1="{start.y:g}" '
                f'x2="{end.x:g}" y2="{end.y:g}" '
                'stroke="#ff9f43" stroke-width=".8" marker-end="url(#arrow)"/>'
            )
    svg = _document(scene, body)
    if path is not None:
        _write(path, svg)
    return svg


def _ordered_nodes(scene: SceneProtocol) -> list[Node]:
    nodes = [node for node in scene.nodes if not isinstance(node, Group)]
    return sorted(nodes, key=lambda node: (node.z, node.full_id))


def _element(node: Node, override: dict[str, Any] | None = None) -> str:
    attributes = _style(node, override)
    identity = f'data-spatial-id="{escape(node.full_id)}"'
    if isinstance(node, Circle):
        return (
            f'<circle {identity} cx="{node.center_point.x:g}" '
            f'cy="{node.center_point.y:g}" r="{node.radius:g}" {attributes}/>'
        )
    if isinstance(node, Ellipse):
        transform = (
            f' transform="rotate({getattr(node, "rotation", 0):g} '
            f'{node.center_point.x:g} {node.center_point.y:g})"'
            if getattr(node, "rotation", 0)
            else ""
        )
        return (
            f'<ellipse {identity} cx="{node.center_point.x:g}" '
            f'cy="{node.center_point.y:g}" rx="{node.rx:g}" '
            f'ry="{node.ry:g}"{transform} {attributes}/>'
        )
    if isinstance(node, Rect):
        center = node.center
        transform = (
            f' transform="rotate({node.rotation:g} {center.x:g} {center.y:g})"'
            if node.rotation
            else ""
        )
        return (
            f'<rect {identity} x="{node.x:g}" y="{node.y:g}" '
            f'width="{node.width:g}" height="{node.height:g}" '
            f'rx="{node.radius:g}"{transform} {attributes}/>'
        )
    if isinstance(node, Line):
        return (
            f'<line {identity} x1="{node.start.x:g}" y1="{node.start.y:g}" '
            f'x2="{node.end.x:g}" y2="{node.end.y:g}" {attributes}/>'
        )
    if isinstance(node, Path):
        return f'<path {identity} d="{escape(node.svg_data())}" {attributes}/>'
    if isinstance(node, CompoundRegion):
        data = " ".join(
            (
                f"M {points[0].x:g},{points[0].y:g} "
                + " ".join(f"L {point.x:g},{point.y:g}" for point in points[1:])
                + " Z"
            )
            for points, _ in node.contours
            if points
        )
        return f'<path {identity} d="{data}" {attributes}/>'
    if isinstance(node, Polygon):
        points = " ".join(f"{point.x:g},{point.y:g}" for point in node.points)
        return f'<polygon {identity} points="{points}" {attributes}/>'
    if isinstance(node, Polyline):
        points = " ".join(f"{point.x:g},{point.y:g}" for point in node.points)
        return f'<polyline {identity} points="{points}" {attributes}/>'
    if isinstance(node, Text):
        rotation = float(node.metadata.get("rotation", 0))
        transform = (
            f' transform="rotate({rotation:g} {node.position.x:g} {node.position.y:g})"'
            if rotation
            else ""
        )
        return (
            f'<text {identity} x="{node.position.x:g}" y="{node.position.y:g}" '
            f'font-size="{node.font_size:g}"{transform} {attributes}>'
            f"{escape(node.text)}</text>"
        )
    return ""


def _style(node: Node, override: dict[str, Any] | None = None) -> str:
    values: dict[str, Any] = {
        "fill": "none",
        "stroke": "#20242b",
        "stroke_width": 2,
        "stroke_linecap": "round",
        "stroke_linejoin": "round",
    }
    values.update(node.style)
    values.update(override or {})
    return " ".join(
        f'{key.replace("_", "-")}="{escape(str(value))}"'
        for key, value in values.items()
        if value is not None
    )


def canvas_commands(
    scene: SceneProtocol,
    *,
    include_guides: bool = False,
    roles: set[str] | None = None,
) -> list[dict[str, Any]]:
    commands: list[dict[str, Any]] = []
    for node in _ordered_nodes(scene):
        if not node.visible and not (include_guides and node.guide):
            continue
        if node.guide and not include_guides:
            continue
        if roles is not None and node.role not in roles:
            continue
        state_hash = _node_state_hash(node)
        cache_key = ("canvas", node.full_id)
        cached = scene._render_cache.get(cache_key)
        if cached is not None and cached[0] == state_hash:
            command = deepcopy(cached[1])
        else:
            command = {
                "op": "draw",
                "id": node.full_id,
                "type": type(node).__name__.lower(),
                "z": node.z,
                "style": dict(node.style),
                "role": node.role,
                "guide": node.guide,
                "visible": node.visible,
                "geometry": node.geometry_dict(),
            }
            scene._render_cache[cache_key] = (state_hash, deepcopy(command))
        commands.append(command)
    return commands


def canvas_document(
    scene: SceneProtocol,
    *,
    include_guides: bool = False,
    roles: set[str] | None = None,
) -> dict[str, Any]:
    return {
        "schema": "spatial.canvas",
        "schema_version": 1,
        "canvas": {"width": scene.width, "height": scene.height},
        "capabilities": {
            "semantic_ids": True,
            "guides": True,
            "roles": ["normal", "structural", "detail", "guide"],
        },
        "commands": canvas_commands(
            scene,
            include_guides=include_guides,
            roles=roles,
        ),
    }


def _document(
    scene: SceneProtocol,
    body: list[str],
    *,
    view_box: tuple[float, float, float, float] | None = None,
) -> str:
    box = view_box or (0, 0, scene.width, scene.height)
    return "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            (
                f'<svg xmlns="http://www.w3.org/2000/svg" '
                f'width="{scene.width:g}" height="{scene.height:g}" '
                f'viewBox="{box[0]:g} {box[1]:g} {box[2]:g} {box[3]:g}">'
            ),
            *body,
            "</svg>",
        ]
    )


def _cached_element(scene: SceneProtocol, node: Node) -> str:
    state_hash = _node_state_hash(node)
    cache_key = ("svg", node.full_id)
    cached = scene._render_cache.get(cache_key)
    if cached is not None and cached[0] == state_hash:
        return str(cached[1])
    element = _element(node)
    scene._render_cache[cache_key] = (state_hash, element)
    return element


def _node_state_hash(node: Node) -> str:
    payload = node.to_dict(recursive=False)
    return sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


def _write(path: str | FilePath, content: str) -> None:
    output = FilePath(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(content, encoding="utf-8")
