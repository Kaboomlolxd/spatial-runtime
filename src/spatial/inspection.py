from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any

from .geometry import Bounds, Point
from .node import Group, Node
from .protocols import SceneProtocol


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    severity: str
    node_id: str
    message: str

    def __str__(self) -> str:
        return f"{self.severity} {self.node_id}: {self.message}"

    @property
    def is_error(self) -> bool:
        return self.severity.upper() == "ERROR"


class Inspector:
    """LLM-oriented compact spatial introspection."""

    def __init__(self, scene: SceneProtocol) -> None:
        self.scene = scene

    def text(
        self,
        target: str | list[str] | None = None,
        *,
        detail: str = "summary",
    ) -> str:
        if detail not in {"summary", "normal", "full"}:
            raise ValueError("detail must be 'summary', 'normal', or 'full'")
        roots = self._roots(target)
        lines = [f"CANVAS {self.scene.width:g} x {self.scene.height:g}"]
        for root in roots:
            self._describe(root, lines, depth=0, detail=detail)
        if self.scene.constraints.constraints:
            lines.append("")
            lines.append("CONSTRAINTS")
            for constraint in self.scene.constraints.constraints:
                lines.append(f"  - {constraint.description}")
        if getattr(self.scene, "relations", None):
            lines.append("")
            lines.append("RELATIONS")
            for relation in self.scene.relations:
                lines.append(f"  - {relation.description}")
        issues = self.validate()
        if issues:
            lines.append("")
            lines.append("WARNINGS")
            lines.extend(f"  - {issue}" for issue in issues)
        return "\n".join(lines)

    def structured(
        self,
        target: str | list[str] | None = None,
        *,
        detail: str = "summary",
    ) -> dict[str, Any]:
        roots = self._roots(target)
        return {
            "schema": "spatial.inspection",
            "schema_version": 1,
            "canvas": {"width": self.scene.width, "height": self.scene.height},
            "nodes": [_structured_node(node, detail=detail) for node in roots],
            "constraints": [
                _constraint_document(constraint)
                for constraint in self.scene.constraints.constraints
            ],
            "relations": [
                {
                    "kind": relation.kind,
                    "source": relation.source,
                    "target": relation.target,
                    "parameters": relation.parameters,
                }
                for relation in getattr(self.scene, "relations", ())
            ],
            "warnings": [
                {
                    "severity": issue.severity,
                    "node_id": issue.node_id,
                    "message": issue.message,
                }
                for issue in self.validate()
            ],
            "capabilities": {
                "detail_levels": ["summary", "normal", "full"],
                "occupancy": True,
                "patches": True,
            },
        }

    def occupancy(
        self,
        region: str | None = None,
        *,
        resolution: tuple[int, int] = (12, 12),
    ) -> str:
        columns, rows = resolution
        if columns <= 0 or rows <= 0:
            raise ValueError("Occupancy resolution must be positive")
        bounds = (
            self.scene[region].bounds
            if region
            else Bounds(0, 0, self.scene.width, self.scene.height)
        )
        nodes = [
            node
            for node in self.scene.nodes
            if not isinstance(node, Group)
            and node.visible
            and not node.guide
            and bounds.intersects(node.bounds)
        ]
        nodes.sort(key=lambda node: node.z)
        symbols: dict[str, str] = {}
        grid: list[str] = []
        for row in range(rows):
            y = bounds.top + (row + 0.5) * bounds.height / rows
            line = []
            for column in range(columns):
                x = bounds.left + (column + 0.5) * bounds.width / columns
                selected = next(
                    (
                        node
                        for node in reversed(nodes)
                        if _node_contains(node, Point(x, y))
                    ),
                    None,
                )
                if selected is None:
                    line.append(".")
                    continue
                symbol = str(
                    selected.metadata.get("occupancy_symbol") or _symbol(selected)
                )
                symbols.setdefault(symbol, selected.full_id)
                line.append(symbol)
            grid.append("".join(line))
        legend = " ".join(f"{symbol}={node_id}" for symbol, node_id in symbols.items())
        return "\n".join(grid + ([legend] if legend else []))

    def validate(self) -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []
        if (
            not isfinite(self.scene.width)
            or not isfinite(self.scene.height)
            or self.scene.width <= 0
            or self.scene.height <= 0
        ):
            issues.append(
                ValidationIssue(
                    "ERROR",
                    self.scene.id,
                    "canvas dimensions must be finite and positive",
                )
            )
        canvas = Bounds(0, 0, self.scene.width, self.scene.height)
        walked = list(self.scene.root.walk(include_self=False))
        walked_ids = [node.full_id for node in walked]
        if len(walked_ids) != len(set(walked_ids)):
            issues.append(
                ValidationIssue(
                    "ERROR", self.scene.id, "scene hierarchy has duplicate ids"
                )
            )
        if set(walked_ids) != set(self.scene._index):
            issues.append(
                ValidationIssue(
                    "ERROR",
                    self.scene.id,
                    "scene index does not match the hierarchy",
                )
            )
        for node in self.scene.nodes:
            if node.parent is None:
                issues.append(
                    ValidationIssue(
                        "ERROR", node.id, "node is detached from the hierarchy"
                    )
                )
            if node.scene is not self.scene:
                issues.append(
                    ValidationIssue(
                        "ERROR", node.full_id, "node is attached to the wrong scene"
                    )
                )
            bounds = node.bounds
            if not all(isfinite(value) for value in bounds.as_tuple()):
                issues.append(
                    ValidationIssue(
                        "ERROR", node.full_id, "geometry contains non-finite values"
                    )
                )
            for dependency in node.dependencies:
                if dependency not in self.scene:
                    issues.append(
                        ValidationIssue(
                            "ERROR",
                            node.full_id,
                            f"dependency {dependency!r} does not exist",
                        )
                    )
            if isinstance(node, Group) or node.guide or not node.visible:
                continue
            if not canvas.contains_bounds(node.bounds):
                issues.append(
                    ValidationIssue("WARNING", node.full_id, "extends outside canvas")
                )
            must_cover = node.metadata.get("must_cover", ())
            for target_id in must_cover:
                if target_id in self.scene and not node.bounds.intersects(
                    self.scene[target_id].bounds
                ):
                    issues.append(
                        ValidationIssue(
                            "WARNING",
                            node.full_id,
                            f"does not cover required target {target_id}",
                        )
                    )
            must_not_cover = node.metadata.get("must_not_cover", ())
            for target_id in must_not_cover:
                try:
                    target = self.scene[target_id]
                except KeyError:
                    issues.append(
                        ValidationIssue(
                            "WARNING",
                            node.full_id,
                            f"occlusion target {target_id!r} does not exist",
                        )
                    )
                    continue
                overlap = node.bounds.intersection(target.bounds)
                if overlap and overlap.area > 0:
                    issues.append(
                        ValidationIssue(
                            "WARNING",
                            node.full_id,
                            f"overlaps protected {target.full_id} by {overlap.area:g}px²",
                        )
                    )
        collidable = [
            node
            for node in self.scene.nodes
            if node.visible
            and not node.guide
            and bool(node.metadata.get("collision"))
            and not isinstance(node, Group)
        ]
        for index, first in enumerate(collidable):
            allowed = set(first.metadata.get("may_cover", ()))
            for second in collidable[index + 1 :]:
                if second.full_id in allowed or first.full_id in set(
                    second.metadata.get("may_cover", ())
                ):
                    continue
                overlap = first.bounds.intersection(second.bounds)
                if overlap and overlap.area > 0:
                    issues.append(
                        ValidationIssue(
                            "WARNING",
                            first.full_id,
                            f"collides with {second.full_id} by {overlap.area:g}px²",
                        )
                    )
        for relation in self.scene.relations:
            self._validate_reference(
                relation.source, relation.source, "relation", issues
            )
            targets = (
                relation.target
                if isinstance(relation.target, tuple)
                else (relation.target,)
            )
            for relation_target in targets:
                self._validate_reference(
                    str(relation_target), relation.source, "relation", issues
                )
        for constraint in self.scene.constraints.constraints:
            constraint_owner = str(getattr(constraint, "source", self.scene.id))
            for field in ("source", "target", "container"):
                reference = getattr(constraint, field, None)
                if reference is not None:
                    self._validate_reference(
                        str(reference), constraint_owner, "constraint", issues
                    )
        return issues

    def _validate_reference(
        self,
        reference: str,
        owner: str,
        kind: str,
        issues: list[ValidationIssue],
    ) -> None:
        try:
            self.scene.resolve_anchor(reference)
        except (KeyError, ValueError):
            issues.append(
                ValidationIssue(
                    "ERROR",
                    owner,
                    f"{kind} reference {reference!r} does not exist",
                )
            )

    def proportions(self, target: str) -> dict[str, float]:
        node = self.scene[target]
        children = list(node.descendants()) if isinstance(node, Group) else []
        result: dict[str, float] = {}
        for child in children:
            if node.bounds.width:
                result[f"{child.full_id}.width / {node.full_id}.width"] = (
                    child.bounds.width / node.bounds.width
                )
            if node.bounds.height:
                result[f"{child.full_id}.height / {node.full_id}.height"] = (
                    child.bounds.height / node.bounds.height
                )
        return result

    def _roots(self, target: str | list[str] | None) -> list[Node]:
        if target is None:
            return list(self.scene.root.children)
        if isinstance(target, str):
            return [self.scene[target]]
        return [self.scene[node_id] for node_id in target]

    def _describe(
        self,
        node: Node,
        lines: list[str],
        *,
        depth: int,
        detail: str,
    ) -> None:
        indent = "  " * depth
        bounds = node.bounds
        suffix = (
            f" [{bounds.left:g},{bounds.top:g} -> {bounds.right:g},{bounds.bottom:g}]"
        )
        if node.tags:
            suffix += f" tags={','.join(sorted(node.tags))}"
        if node.role != "normal":
            suffix += f" role={node.role}"
        lines.append(f"{indent}{node.id}{suffix}")
        if detail in {"normal", "full"}:
            anchors = node.anchors()
            explicit = [
                (name, point)
                for name, point in anchors.items()
                if name in node._anchors
            ]
            for name, point in explicit:
                lines.append(f"{indent}  @{name}=({point.x:g},{point.y:g})")
            if node.frame and detail == "full":
                lines.append(
                    f"{indent}  frame=({node.frame.width:g}×{node.frame.height:g}, "
                    f"rotation={node.frame.rotation:g}°)"
                )
        if isinstance(node, Group):
            children = sorted(node.children, key=lambda child: (child.z, child.id))
            lod = node.metadata.get("lod", {})
            if detail == "summary" and lod.get("summary"):
                lines.append(f"{indent}  {lod['summary']}")
                return
            if detail == "summary" and len(children) > 12:
                lines.append(f"{indent}  {len(children)} children")
                return
            for child in children:
                self._describe(child, lines, depth=depth + 1, detail=detail)


def _constraint_document(constraint: Any) -> dict[str, Any]:
    from .serialization import constraint_to_dict

    return constraint_to_dict(constraint)


def _structured_node(node: Node, *, detail: str) -> dict[str, Any]:
    data = node.to_dict(recursive=False)
    if detail == "full":
        data["handles"] = {
            name: {
                "kind": handle.kind,
                "value": (
                    handle.value.as_tuple()
                    if isinstance(handle.value, Point)
                    else handle.value
                ),
            }
            for name, handle in node.handles().items()
        }
    if isinstance(node, Group) and detail != "summary":
        data["children"] = [
            _structured_node(child, detail=detail) for child in node.children
        ]
    return data


def _symbol(node: Node) -> str:
    candidates = sorted(node.tags) + [node.id]
    for candidate in candidates:
        for character in candidate.upper():
            if character.isalnum():
                return character
    return "#"


def _node_contains(node: Node, point: Point) -> bool:
    contains = getattr(node, "contains", None)
    return bool(contains(point)) if callable(contains) else node.bounds.contains(point)
