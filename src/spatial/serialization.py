from __future__ import annotations

import json
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path as FilePath
from typing import TYPE_CHECKING, Any, cast

from .component import Component, FrozenComponent, LayerGroup
from .constraints import (
    AlignConstraint,
    Constraint,
    DistanceConstraint,
    InsideConstraint,
    MinimumGapConstraint,
    OffsetConstraint,
    ParallelConstraint,
)
from .derived import Envelope, Hull, Ribbon, StrokeRegion, Tube
from .geometry import Frame, Point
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
from .procedural import Bundle
from .relationships import Relation
from .skeleton import Bone, Skeleton
from .surface import Surface

if TYPE_CHECKING:
    from .protocols import SceneProtocol
    from .scene import Scene


SCENE_SCHEMA = "spatial.scene"
SCENE_SCHEMA_VERSION = 1


class SceneSchemaError(ValueError):
    """The serialized scene document is malformed or unsupported."""


class SceneEncodeError(TypeError):
    """A runtime object cannot be represented by the scene schema."""


class UnknownNodeTypeError(SceneSchemaError):
    """The scene references a node codec that is not registered."""


NodeEncoder = Callable[[Node], dict[str, Any]]
NodeDecoder = Callable[[dict[str, Any], dict[str, Any]], Node]


@dataclass(frozen=True, slots=True)
class NodeCodec:
    tag: str
    node_type: type[Node]
    encode: NodeEncoder
    decode: NodeDecoder


_CODECS_BY_CLASS: dict[type[Node], NodeCodec] = {}
_CODECS_BY_TAG: dict[str, NodeCodec] = {}


def register_node_codec(
    node_type: type[Node],
    tag: str,
    decoder: NodeDecoder,
    encoder: NodeEncoder | None = None,
) -> None:
    """Register an exact node codec.

    Registration is deliberately exact rather than inheritance based: custom
    subclasses must declare their interchange contract instead of being
    silently flattened to a base shape.
    """

    if not tag or tag in _CODECS_BY_TAG:
        raise ValueError(f"Duplicate or invalid node codec tag {tag!r}")
    if node_type in _CODECS_BY_CLASS:
        raise ValueError(f"Codec already registered for {node_type.__qualname__}")
    codec = NodeCodec(
        tag, node_type, encoder or (lambda node: node.geometry_dict()), decoder
    )
    _CODECS_BY_CLASS[node_type] = codec
    _CODECS_BY_TAG[tag] = codec


def scene_to_dict(scene: SceneProtocol) -> dict[str, Any]:
    return {
        "schema": SCENE_SCHEMA,
        "schema_version": SCENE_SCHEMA_VERSION,
        "scene": {
            "id": scene.id,
            "width": scene.width,
            "height": scene.height,
            "styles": deepcopy(scene.styles.presets),
        },
        "nodes": [_encode_node(child) for child in scene.root.children],
        "constraints": [
            constraint_to_dict(constraint)
            for constraint in scene.constraints.constraints
        ],
        "relations": [relation_to_dict(relation) for relation in scene.relations],
    }


def save_scene(scene: SceneProtocol, path: str | FilePath) -> None:
    output = FilePath(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(scene_to_dict(scene), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def load_scene(path: str | FilePath) -> Scene:
    try:
        data = json.loads(FilePath(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SceneSchemaError(f"Unable to read scene document: {exc}") from exc
    return scene_from_dict(data)


def scene_from_dict(data: dict[str, Any]) -> Scene:
    from .scene import Scene

    if not isinstance(data, dict):
        raise SceneSchemaError("Scene document must be a JSON object")
    if data.get("schema") != SCENE_SCHEMA:
        if "width" in data and "height" in data:
            raise SceneSchemaError(
                "Unversioned Spatial Runtime 1.x scenes are not supported by 2.0; "
                "regenerate this snapshot from its canonical Python drawing source."
            )
        raise SceneSchemaError(
            f"Expected schema {SCENE_SCHEMA!r}, got {data.get('schema')!r}"
        )
    if data.get("schema_version") != SCENE_SCHEMA_VERSION:
        raise SceneSchemaError(
            f"Unsupported {SCENE_SCHEMA} schema version "
            f"{data.get('schema_version')!r}; expected {SCENE_SCHEMA_VERSION}"
        )
    header = data.get("scene")
    if not isinstance(header, dict):
        raise SceneSchemaError("Scene document is missing the scene header")
    try:
        scene = Scene(header["width"], header["height"], id=header.get("id", "scene"))
    except (KeyError, TypeError, ValueError) as exc:
        raise SceneSchemaError(f"Invalid scene header: {exc}") from exc
    styles = header.get("styles")
    if styles is not None:
        if not isinstance(styles, dict):
            raise SceneSchemaError("scene.styles must be an object")
        scene.styles.presets = deepcopy(
            cast(dict[str, dict[str, dict[str, Any]]], styles)
        )
    for node_data in _list_field(data, "nodes"):
        scene.add(node_from_dict(node_data))
    for relation_data in _list_field(data, "relations"):
        relation = relation_from_dict(relation_data)
        scene.relate(
            relation.kind,
            relation.source,
            relation.target,
            **relation.parameters,
        )
    decoded_constraints: list[Constraint] = [
        constraint_from_dict(constraint_data)
        for constraint_data in _list_field(data, "constraints")
    ]
    for decoded_constraint in decoded_constraints:
        scene.constraints.add(decoded_constraint)
    return scene


def node_to_dict(node: Node) -> dict[str, Any]:
    return _encode_node(node)


def node_from_dict(data: dict[str, Any]) -> Node:
    if not isinstance(data, dict):
        raise SceneSchemaError("Node record must be an object")
    tag = data.get("type")
    codec = _CODECS_BY_TAG.get(str(tag))
    if codec is None:
        raise UnknownNodeTypeError(f"Unknown node type {tag!r}")
    common = _common_from_dict(data)
    geometry = data.get("geometry", {})
    if not isinstance(geometry, dict):
        raise SceneSchemaError(f"Node {data.get('id')!r} geometry must be an object")
    try:
        node = codec.decode(geometry, common)
    except (KeyError, TypeError, ValueError) as exc:
        raise SceneSchemaError(
            f"Invalid {tag!r} node {data.get('id')!r}: {exc}"
        ) from exc
    anchors = data.get("anchors", {})
    if not isinstance(anchors, dict):
        raise SceneSchemaError(f"Node {node.id!r} anchors must be an object")
    for name, point in anchors.items():
        node.anchor(str(name), Point.coerce(point))
    if isinstance(node, Group):
        children = data.get("children", [])
        if not isinstance(children, list):
            raise SceneSchemaError(f"Node {node.id!r} children must be an array")
        for child in children:
            node.add(node_from_dict(child))
    return node


def constraint_to_dict(constraint: Constraint) -> dict[str, Any]:
    if isinstance(constraint, AlignConstraint):
        return {
            "type": "align",
            "source": constraint.source,
            "target": constraint.target,
            "axis": constraint.axis,
        }
    if isinstance(constraint, OffsetConstraint):
        return {
            "type": "offset",
            "source": constraint.source,
            "target": constraint.target,
            "offset": constraint.offset.as_tuple(),
        }
    if isinstance(constraint, DistanceConstraint):
        return {
            "type": "distance",
            "source": constraint.source,
            "target": constraint.target,
            "distance": constraint.distance,
        }
    if isinstance(constraint, InsideConstraint):
        return {
            "type": "inside",
            "source": constraint.source,
            "container": constraint.container,
            "padding": constraint.padding,
        }
    if isinstance(constraint, MinimumGapConstraint):
        return {
            "type": "minimum_gap",
            "source": constraint.source,
            "target": constraint.target,
            "axis": constraint.axis,
            "gap": constraint.gap,
            "direction": constraint.direction,
        }
    if isinstance(constraint, ParallelConstraint):
        return {
            "type": "parallel",
            "source": constraint.source,
            "target": constraint.target,
            "perpendicular": constraint.perpendicular,
        }
    raise SceneEncodeError(
        f"No constraint codec registered for {type(constraint).__qualname__}"
    )


def constraint_from_dict(data: dict[str, Any]) -> Constraint:
    if not isinstance(data, dict):
        raise SceneSchemaError("Constraint record must be an object")
    kind = data.get("type")
    try:
        if kind == "align":
            return AlignConstraint(data["source"], data["target"], data["axis"])
        if kind == "offset":
            return OffsetConstraint(
                data["source"], data["target"], Point.coerce(data["offset"])
            )
        if kind == "distance":
            return DistanceConstraint(
                data["source"], data["target"], float(data["distance"])
            )
        if kind == "inside":
            return InsideConstraint(
                data["source"], data["container"], float(data.get("padding", 0))
            )
        if kind == "minimum_gap":
            return MinimumGapConstraint(
                data["source"],
                data["target"],
                data["axis"],
                float(data["gap"]),
                int(data.get("direction", 1)),
            )
        if kind == "parallel":
            return ParallelConstraint(
                data["source"], data["target"], bool(data.get("perpendicular", False))
            )
    except (KeyError, TypeError, ValueError) as exc:
        raise SceneSchemaError(f"Invalid {kind!r} constraint: {exc}") from exc
    raise SceneSchemaError(f"Unknown constraint type {kind!r}")


def relation_to_dict(relation: Relation) -> dict[str, Any]:
    return {
        "kind": relation.kind,
        "source": relation.source,
        "target": relation.target,
        "parameters": deepcopy(relation.parameters),
    }


def relation_from_dict(data: dict[str, Any]) -> Relation:
    if not isinstance(data, dict):
        raise SceneSchemaError("Relation record must be an object")
    try:
        target = data["target"]
        if isinstance(target, list):
            target = tuple(str(item) for item in target)
        return Relation(
            str(data["kind"]),
            str(data["source"]),
            target,
            deepcopy(data.get("parameters", {})),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise SceneSchemaError(f"Invalid relation: {exc}") from exc


def _encode_node(node: Node) -> dict[str, Any]:
    if isinstance(node, Component) and type(node) is not Component:
        tag = "frozen_component"
        geometry = {
            "component_class": f"{type(node).__module__}.{type(node).__qualname__}",
            "layers": list(node._materialized_layers),
            "frozen": True,
        }
    else:
        codec = _CODECS_BY_CLASS.get(type(node))
        if codec is None:
            raise SceneEncodeError(
                f"No node codec registered for {type(node).__module__}."
                f"{type(node).__qualname__}"
            )
        tag = codec.tag
        geometry = codec.encode(node)
    data: dict[str, Any] = {
        "type": tag,
        "id": node.id,
        "tags": sorted(node.tags),
        "anchors": {
            name: point.as_tuple() for name, point in sorted(node._anchors.items())
        },
        "frame": _frame_to_dict(node.frame),
        "style": deepcopy(node.style),
        "metadata": deepcopy(node.metadata),
        "z": node.z,
        "visible": node.visible,
        "guide": node.guide,
        "role": node.role,
        "dependencies": sorted(node.dependencies),
        "geometry": geometry,
    }
    if isinstance(node, Group):
        data["children"] = [_encode_node(child) for child in node.children]
    return data


def _common_from_dict(data: dict[str, Any]) -> dict[str, Any]:
    try:
        return {
            "id": str(data["id"]),
            "tags": set(data.get("tags", ())),
            "frame": _frame_from_dict(data.get("frame")),
            "style": deepcopy(data.get("style", {})),
            "metadata": deepcopy(data.get("metadata", {})),
            "z": float(data.get("z", 0)),
            "visible": bool(data.get("visible", True)),
            "guide": bool(data.get("guide", False)),
            "role": str(data.get("role", "normal")),
            "dependencies": set(data.get("dependencies", ())),
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise SceneSchemaError(f"Invalid common node fields: {exc}") from exc


def _frame_to_dict(frame: Frame | None) -> dict[str, Any] | None:
    if frame is None:
        return None
    return {
        "center": frame.center.as_tuple(),
        "width": frame.width,
        "height": frame.height,
        "rotation": frame.rotation,
        "parent": _frame_to_dict(frame.parent),
    }


def _frame_from_dict(data: dict[str, Any] | None) -> Frame | None:
    if not data:
        return None
    if not isinstance(data, dict):
        raise SceneSchemaError("frame must be an object or null")
    return Frame(
        Point.coerce(data["center"]),
        float(data["width"]),
        float(data["height"]),
        float(data.get("rotation", 0)),
        _frame_from_dict(data.get("parent")),
    )


def _list_field(data: dict[str, Any], name: str) -> list[Any]:
    value = data.get(name, [])
    if not isinstance(value, list):
        raise SceneSchemaError(f"{name} must be an array")
    return value


def _decode_group(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    return Group(**common)


def _decode_layer_group(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    return LayerGroup(**common)


def _decode_frozen_component(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    return FrozenComponent(
        component_class=str(geometry["component_class"]),
        layers=list(geometry.get("layers", ())),
        **common,
    )


def _decode_circle(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    return Circle(geometry["center"], geometry["radius"], **common)


def _decode_ellipse(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    node = Ellipse(geometry["center"], geometry["rx"], geometry["ry"], **common)
    node.rotation = float(geometry.get("rotation", 0))
    return node


def _decode_rect(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    node = Rect(
        geometry["x"],
        geometry["y"],
        geometry["width"],
        geometry["height"],
        radius=geometry.get("radius", 0),
        **common,
    )
    node.rotation = float(geometry.get("rotation", 0))
    return node


def _decode_line(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    return Line(geometry["start"], geometry["end"], **common)


def _decode_path(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    commands = geometry["commands"]
    if not commands or not commands[0][1]:
        raise SceneSchemaError("Path requires an initial move command")
    node = Path(commands[0][1][0], **common)
    node.commands = [
        (str(command), tuple(Point.coerce(point) for point in points))
        for command, points in commands
    ]
    node._current = next(
        points[-1]
        for command, points in reversed(node.commands)
        if points and command != "Z"
    )
    return node


def _decode_polyline(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    return Polyline(
        geometry["points"], closed=bool(geometry.get("closed", False)), **common
    )


def _decode_polygon(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    return Polygon(geometry["points"], **common)


def _decode_polygon_subclass(
    node_type: type[Polygon],
) -> NodeDecoder:
    def decode(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
        node = node_type.__new__(node_type)
        Polygon.__init__(node, geometry["points"], **common)
        return node

    return decode


def _decode_surface(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    node = Surface.__new__(Surface)
    Polygon.__init__(node, geometry["points"], **common)
    node.top_boundary = [Point.coerce(point) for point in geometry["boundaries"]["top"]]
    node.left_boundary = [
        Point.coerce(point) for point in geometry["boundaries"]["left"]
    ]
    node.right_boundary = [
        Point.coerce(point) for point in geometry["boundaries"]["right"]
    ]
    node.bottom_boundary = [
        Point.coerce(point) for point in geometry["boundaries"]["bottom"]
    ]
    return node


def _decode_compound(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    return CompoundRegion(
        [
            (contour["points"], bool(contour["additive"]))
            for contour in geometry["contours"]
        ],
        operation=str(geometry.get("operation", "compound")),
        **common,
    )


def _decode_text(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    node = Text(
        str(geometry["text"]),
        geometry["position"],
        font_size=float(geometry.get("font_size", 16)),
        **common,
    )
    if float(geometry.get("rotation", 0)) != 0:
        node.metadata["rotation"] = float(geometry["rotation"])
    return node


def _decode_skeleton(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    node = Skeleton(**common)
    for name, joint in geometry.get("joints", {}).items():
        if isinstance(joint, dict):
            node.joint(name, joint["point"], fixed=bool(joint.get("fixed", False)))
        else:
            node.joint(name, joint)
    node.bones = [
        Bone(
            str(item["start"]),
            str(item["end"]),
            float(item["length"]),
            float(item["angle"]),
        )
        for item in geometry.get("bones", ())
    ]
    return node


def _encode_bundle(node: Node) -> dict[str, Any]:
    assert isinstance(node, Bundle)
    return {
        "spine": _encode_node(node.spine),
        "count": node.count,
        "spread": node.spread,
        "jitter": node.jitter,
        "seed": node.seed,
    }


def _decode_bundle(geometry: dict[str, Any], common: dict[str, Any]) -> Node:
    node = Bundle.__new__(Bundle)
    Group.__init__(node, **common)
    spine = node_from_dict(geometry["spine"])
    if not isinstance(spine, (Path, Polyline)):
        raise SceneSchemaError("Bundle spine must be a Path or Polyline")
    node.spine = spine
    node.count = int(geometry["count"])
    node.spread = float(geometry["spread"])
    node.jitter = float(geometry.get("jitter", 0))
    node.seed = str(geometry.get("seed", 0))
    return node


register_node_codec(Group, "group", _decode_group)
register_node_codec(LayerGroup, "layer_group", _decode_layer_group)
register_node_codec(FrozenComponent, "frozen_component", _decode_frozen_component)
register_node_codec(Circle, "circle", _decode_circle)
register_node_codec(Ellipse, "ellipse", _decode_ellipse)
register_node_codec(Rect, "rect", _decode_rect)
register_node_codec(Line, "line", _decode_line)
register_node_codec(Path, "path", _decode_path)
register_node_codec(Polyline, "polyline", _decode_polyline)
register_node_codec(Polygon, "polygon", _decode_polygon)
register_node_codec(Ribbon, "ribbon", _decode_polygon_subclass(Ribbon))
register_node_codec(Tube, "tube", _decode_polygon_subclass(Tube))
register_node_codec(Envelope, "envelope", _decode_polygon_subclass(Envelope))
register_node_codec(Hull, "hull", _decode_polygon_subclass(Hull))
register_node_codec(
    StrokeRegion, "stroke_region", _decode_polygon_subclass(StrokeRegion)
)
register_node_codec(Surface, "surface", _decode_surface)
register_node_codec(CompoundRegion, "compound_region", _decode_compound)
register_node_codec(Text, "text", _decode_text)
register_node_codec(Skeleton, "skeleton", _decode_skeleton)
register_node_codec(Bundle, "bundle", _decode_bundle, _encode_bundle)
