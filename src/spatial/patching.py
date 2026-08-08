from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .geometry import Point
from .node import Group
from .serialization import (
    constraint_from_dict,
    constraint_to_dict,
    node_from_dict,
    scene_from_dict,
    scene_to_dict,
)

if TYPE_CHECKING:
    from .protocols import SceneProtocol
    from .scene import EditResult


PATCH_SCHEMA = "spatial.patch"
PATCH_SCHEMA_VERSION = 1


class PatchSchemaError(ValueError):
    """A declarative patch is malformed or contains an unknown operation."""


@dataclass(frozen=True, slots=True)
class PatchResult:
    label: str
    applied: bool
    dry_run: bool
    edit: EditResult
    canvas: dict[str, Any]


def apply_patch(
    scene: SceneProtocol,
    patch: dict[str, Any],
    *,
    dry_run: bool = False,
    allow_invalid: bool = False,
) -> PatchResult:
    from .scene import EditRejectedError

    label, operations = _validate_patch(patch)
    if dry_run:
        projected = scene_from_dict(scene_to_dict(scene))
        preview = apply_patch(
            projected,
            patch,
            dry_run=False,
            allow_invalid=allow_invalid,
        )
        return PatchResult(
            label,
            False,
            True,
            preview.edit,
            projected.render_canvas(),
        )

    session = scene.edit(label, allow_invalid=allow_invalid)
    try:
        with session:
            for operation in operations:
                _apply_operation(scene, operation)
    except EditRejectedError as exc:
        return PatchResult(
            label,
            False,
            False,
            exc.result,
            scene.render_canvas(),
        )
    assert session.result is not None
    return PatchResult(
        label,
        True,
        False,
        session.result,
        scene.render_canvas(),
    )


def _validate_patch(patch: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    if not isinstance(patch, dict):
        raise PatchSchemaError("Patch must be an object")
    if patch.get("schema") != PATCH_SCHEMA:
        raise PatchSchemaError(
            f"Expected patch schema {PATCH_SCHEMA!r}, got {patch.get('schema')!r}"
        )
    if patch.get("schema_version") != PATCH_SCHEMA_VERSION:
        raise PatchSchemaError(
            f"Unsupported patch schema version {patch.get('schema_version')!r}"
        )
    operations = patch.get("operations")
    if not isinstance(operations, list) or not operations:
        raise PatchSchemaError("Patch operations must be a non-empty array")
    if not all(isinstance(operation, dict) for operation in operations):
        raise PatchSchemaError("Every patch operation must be an object")
    return str(patch.get("label") or "patch"), operations


def _apply_operation(scene: SceneProtocol, operation: dict[str, Any]) -> None:
    kind = operation.get("op")
    if kind == "add_node":
        node_data = _object(operation, "node")
        parent = operation.get("parent")
        scene.add(node_from_dict(node_data), parent=parent)
        return
    if kind == "remove_node":
        scene.remove(_target(operation))
        return
    if kind == "reparent":
        node = scene[_target(operation)]
        parent_id = operation.get("parent")
        parent = scene.root if parent_id is None else scene[str(parent_id)]
        if not isinstance(parent, Group):
            raise PatchSchemaError("reparent destination must be a group")
        if node is parent or parent in set(node.descendants()):
            raise PatchSchemaError("reparent would create a hierarchy cycle")
        assert node.parent is not None
        node.parent.remove(node)
        parent.add(node)
        scene.rebuild_index()
        return
    if kind == "move":
        scene[_target(operation)].move(
            float(operation.get("dx", 0)),
            float(operation.get("dy", 0)),
        )
        return
    if kind == "move_to":
        scene[_target(operation)].move_to(
            _point(operation, "point"),
            anchor=str(operation.get("anchor", "center")),
        )
        return
    if kind == "scale":
        pivot = operation.get("pivot", "center")
        scene[_target(operation)].scale(
            float(operation["sx"]),
            None if "sy" not in operation else float(operation["sy"]),
            pivot=pivot,
        )
        return
    if kind == "rotate":
        scene[_target(operation)].rotate(
            float(operation["degrees"]),
            pivot=operation.get("pivot", "center"),
        )
        return
    if kind == "edit_handles":
        scene[_target(operation)].edit_handles(**_object(operation, "handles"))
        return
    if kind == "set_style":
        scene[_target(operation)].style.update(_object(operation, "style"))
        return
    if kind == "set_metadata":
        scene[_target(operation)].metadata.update(_object(operation, "metadata"))
        return
    if kind == "set_visibility":
        scene[_target(operation)].visible = bool(operation["visible"])
        return
    if kind == "set_role":
        role = str(operation["role"])
        if role not in {"normal", "structural", "detail", "guide"}:
            raise PatchSchemaError(f"Unknown node role {role!r}")
        scene[_target(operation)].role = role
        return
    if kind == "set_z":
        scene[_target(operation)].z = float(operation["z"])
        return
    if kind == "set_anchor":
        scene[_target(operation)].anchor(
            str(operation["name"]), _point(operation, "point")
        )
        return
    if kind == "add_relation":
        relation = _object(operation, "relation")
        target = relation["target"]
        if isinstance(target, list):
            target = tuple(str(item) for item in target)
        scene.relate(
            str(relation["kind"]),
            str(relation["source"]),
            target,
            **_dict_value(relation.get("parameters", {}), "relation.parameters"),
        )
        return
    if kind == "remove_relation":
        _remove_relation(scene, operation)
        return
    if kind == "add_constraint":
        scene.constraints.add(constraint_from_dict(_object(operation, "constraint")))
        return
    if kind == "remove_constraint":
        _remove_constraint(scene, operation)
        return
    raise PatchSchemaError(f"Unknown patch operation {kind!r}")


def _remove_relation(scene: SceneProtocol, operation: dict[str, Any]) -> None:
    if "index" in operation:
        index = int(operation["index"])
        try:
            removed = scene.relations.pop(index)
        except IndexError as exc:
            raise PatchSchemaError(f"No relation at index {index}") from exc
        _remove_relation_dependencies(
            scene,
            removed.source,
            removed.target if isinstance(removed.target, tuple) else (removed.target,),
        )
        return
    expected = _object(operation, "relation")
    for index, relation in enumerate(scene.relations):
        actual = {
            "kind": relation.kind,
            "source": relation.source,
            "target": relation.target,
            "parameters": relation.parameters,
        }
        normalized = dict(expected)
        if isinstance(normalized.get("target"), list):
            normalized["target"] = tuple(normalized["target"])
        normalized.setdefault("parameters", {})
        if actual == normalized:
            removed = scene.relations.pop(index)
            _remove_relation_dependencies(
                scene,
                removed.source,
                removed.target
                if isinstance(removed.target, tuple)
                else (removed.target,),
            )
            return
    raise PatchSchemaError("Matching relation was not found")


def _remove_relation_dependencies(
    scene: SceneProtocol,
    source: str,
    targets: tuple[str, ...],
) -> None:
    """Remove dependency edges no longer backed by another relation."""

    if source not in scene:
        return
    remaining = {
        target
        for relation in scene.relations
        if relation.source == source
        for target in (
            relation.target
            if isinstance(relation.target, tuple)
            else (relation.target,)
        )
    }
    for target in targets:
        if target not in remaining:
            scene[source].dependencies.discard(target)


def _remove_constraint(scene: SceneProtocol, operation: dict[str, Any]) -> None:
    if "index" in operation:
        index = int(operation["index"])
        try:
            scene.constraints.constraints.pop(index)
        except IndexError as exc:
            raise PatchSchemaError(f"No constraint at index {index}") from exc
        return
    expected = _object(operation, "constraint")
    for index, constraint in enumerate(scene.constraints.constraints):
        if constraint_to_dict(constraint) == expected:
            scene.constraints.constraints.pop(index)
            return
    raise PatchSchemaError("Matching constraint was not found")


def _target(operation: dict[str, Any]) -> str:
    target = operation.get("target")
    if not isinstance(target, str) or not target:
        raise PatchSchemaError("Operation requires a non-empty target")
    return target


def _object(data: dict[str, Any], key: str) -> dict[str, Any]:
    return _dict_value(data.get(key), key)


def _dict_value(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise PatchSchemaError(f"{label} must be an object")
    return value


def _point(data: dict[str, Any], key: str) -> Point:
    try:
        return Point.coerce(data[key])
    except (KeyError, TypeError, ValueError) as exc:
        raise PatchSchemaError(f"{key} must be a two-number point") from exc
