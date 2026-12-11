from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import AbstractContextManager
from copy import deepcopy
from dataclasses import dataclass
from math import atan2, degrees
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, TypeVar, cast

from .component import Component
from .constraints import (
    AlignConstraint,
    Constraint,
    ConstraintEngine,
    DistanceConstraint,
    InsideConstraint,
    MinimumGapConstraint,
    OffsetConstraint,
    ParallelConstraint,
    Placement,
    SolveReport,
)
from .geometry import Bounds, Frame, Point, polygon_area
from .inspection import Inspector, ValidationIssue
from .node import Group, Node
from .pdf import render_pdf
from .raster import RasterImage, render_raster
from .relationships import Relation
from .render import canvas_document, render_blueprint, render_svg
from .style import StyleSheet

if TYPE_CHECKING:
    from .patching import PatchResult

NodeType = TypeVar("NodeType", bound=Node)


@dataclass(slots=True)
class _SceneState:
    root: Group
    constraints: ConstraintEngine
    relations: list[Relation]


@dataclass(frozen=True, slots=True)
class SceneDiff:
    label: str
    added: tuple[str, ...]
    removed: tuple[str, ...]
    changed: dict[str, tuple[dict[str, Any], dict[str, Any]]]

    @property
    def empty(self) -> bool:
        return not (self.added or self.removed or self.changed)

    def __str__(self) -> str:
        lines = [f"EDIT {self.label}"]
        if self.empty:
            return f"{lines[0]}\n  No changes"
        if self.added:
            lines.append("Added:")
            lines.extend(f"  + {node_id}" for node_id in self.added)
        if self.removed:
            lines.append("Removed:")
            lines.extend(f"  - {node_id}" for node_id in self.removed)
        if self.changed:
            lines.append("Changed:")
            for node_id, (before, after) in self.changed.items():
                fields = sorted(
                    key
                    for key in before.keys() | after.keys()
                    if before.get(key) != after.get(key)
                )
                lines.append(f"  ~ {node_id}: {', '.join(fields)}")
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class EditResult:
    label: str
    committed: bool
    diff: SceneDiff
    solve_report: SolveReport
    issues: tuple[ValidationIssue, ...]
    reason: str | None = None


class EditRejectedError(RuntimeError):
    def __init__(self, result: EditResult) -> None:
        self.result = result
        super().__init__(
            result.reason or f"Edit {result.label!r} was rejected and rolled back"
        )


@dataclass(slots=True)
class VisualDiffReport:
    before: str
    after: str
    changed_pixel_ratio: float
    structural: SceneDiff
    changed_nodes: tuple[str, ...]
    diff_image: RasterImage

    def __str__(self) -> str:
        return (
            f"VISUAL DIFF {self.before} -> {self.after}\n"
            f"Changed pixels: {self.changed_pixel_ratio:.2%}\n"
            f"Changed nodes: {', '.join(self.changed_nodes) or 'none'}"
        )


class SceneView:
    def __init__(self, scene: Scene, targets: list[str]) -> None:
        self.scene = scene
        self.targets = targets

    def inspect(self, *, detail: str = "summary", structured: bool = False) -> Any:
        return self.scene.inspect(self.targets, detail=detail, structured=structured)

    def bounds(self) -> Bounds:
        nodes = [self.scene[target] for target in self.targets]
        if not nodes:
            return Bounds(0, 0, 0, 0)
        bounds = nodes[0].bounds
        for node in nodes[1:]:
            bounds = bounds.union(node.bounds)
        return bounds

    def render_blueprint(self, path: str | Path | None = None) -> str:
        # Blueprint rendering remains scene-wide so hierarchy and parent links
        # stay meaningful; the selected IDs are retained for inspection.
        return self.scene.render_blueprint(path)

    def render_svg(self, path: str | Path | None = None, *, padding: float = 0) -> str:
        bounds = self.bounds().expand(padding)
        return render_svg(
            self.scene,
            path,
            targets=set(self.targets),
            view_box=(bounds.left, bounds.top, bounds.width, bounds.height),
        )

    def render_raster(
        self,
        path: str | Path | None = None,
        *,
        scale: float = 1.0,
    ) -> RasterImage:
        # Raster output retains the full scene coordinate system; selected
        # geometry can still be isolated through a temporary role/visibility edit.
        selected = set(self.targets)
        visibility = {node.full_id: node.visible for node in self.scene.nodes}
        try:
            for node in self.scene.nodes:
                node.visible = any(
                    node.full_id == target or node.full_id.startswith(f"{target}.")
                    for target in selected
                )
            return self.scene.render_raster(path, scale=scale)
        finally:
            for node in self.scene.nodes:
                node.visible = visibility[node.full_id]

    def dependencies(self) -> dict[str, set[str]]:
        return {target: self.scene.dependencies(target) for target in self.targets}


class GuideManager(AbstractContextManager["GuideManager"]):
    def __init__(self, scene: Scene) -> None:
        self.scene = scene

    def __enter__(self) -> GuideManager:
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
        node: NodeType,
        *,
        id: str | None = None,
        parent: str | Group | None = None,
    ) -> NodeType:
        node.guide = True
        node.visible = False
        node.role = "guide"
        return self.scene.add(node, id=id, parent=parent)


class Scene:
    """Persistent, addressable spatial world model."""

    def __init__(self, width: float, height: float, *, id: str = "scene") -> None:
        if width <= 0 or height <= 0:
            raise ValueError("Scene width and height must be positive")
        self.width = float(width)
        self.height = float(height)
        self.id = id
        self.root = Group(
            id="__root__", frame=Frame(Point(width / 2, height / 2), width, height)
        )
        self.root.scene = self
        self._index: dict[str, Node] = {}
        self.constraints: ConstraintEngine = ConstraintEngine()
        self.relations: list[Relation] = []
        self.styles: StyleSheet = StyleSheet()
        self.guides = GuideManager(self)
        self.inspector = Inspector(self)
        self._snapshots: dict[str, _SceneState] = {}
        self._undo: list[_SceneState] = []
        self._redo: list[_SceneState] = []
        self._render_cache: dict[tuple[str, str], tuple[str, Any]] = {}
        self.last_diff: SceneDiff | None = None
        self.last_edit: EditResult | None = None

    @property
    def nodes(self) -> list[Node]:
        return list(self._walk_nodes())

    def _walk_nodes(self) -> Iterator[Node]:
        for child in self.root.children:
            yield from child.walk()

    def __getitem__(self, node_id: str) -> Node:
        try:
            return self._index[node_id]
        except KeyError as exc:
            suggestions = [
                candidate for candidate in self._index if candidate.endswith(node_id)
            ]
            hint = f"; matches: {suggestions}" if suggestions else ""
            raise KeyError(f"No scene node {node_id!r}{hint}") from exc

    def __contains__(self, node_id: str) -> bool:
        return node_id in self._index

    def add(
        self,
        node: NodeType,
        *,
        id: str | None = None,
        parent: str | Group | None = None,
    ) -> NodeType:
        requested_id = id or node.id
        if "." in requested_id:
            prefix, local_id = requested_id.rsplit(".", 1)
            if parent is not None:
                raise ValueError("Specify either a dotted id or parent, not both")
            parent = self._ensure_group(prefix)
            node.id = local_id
        elif id is not None:
            node.id = id

        parent_group = (
            self.root
            if parent is None
            else self[parent]
            if isinstance(parent, str)
            else parent
        )
        if not isinstance(parent_group, Group):
            raise TypeError("Scene parent must be a Group or Component")

        parent_group.add(node)
        self._attach_scene(node)
        if isinstance(node, Component):
            node.materialize(self)
            self._attach_scene(node)
        self._register_tree(node)
        return node

    def group(
        self,
        id: str,
        *,
        frame: Frame | None = None,
        parent: str | Group | None = None,
        tags: set[str] | None = None,
        **kwargs: Any,
    ) -> Group:
        group = Group(id=id.rsplit(".", 1)[-1], frame=frame, tags=tags, **kwargs)
        return self.add(group, id=id if parent is None else None, parent=parent)

    def remove(self, node_id: str) -> Node:
        node = self[node_id]
        if node.parent is None:
            raise ValueError("Cannot remove scene root")
        node.parent.remove(node)
        self.rebuild_index()
        return node

    def rebuild_index(self) -> None:
        self._index.clear()
        self._attach_scene(self.root)
        for child in self.root.children:
            self._register_tree(child)

    def _ensure_group(self, path: str) -> Group:
        current = self.root
        accumulated: list[str] = []
        for part in path.split("."):
            accumulated.append(part)
            full_id = ".".join(accumulated)
            existing = self._index.get(full_id)
            if existing is not None:
                if not isinstance(existing, Group):
                    raise TypeError(f"{full_id!r} exists but is not a group")
                current = existing
                continue
            group = Group(id=part)
            current.add(group)
            self._attach_scene(group)
            self._register_tree(group)
            current = group
        return current

    def _attach_scene(self, node: Node) -> None:
        node.scene = self
        if isinstance(node, Group):
            for child in node.children:
                child.parent = node
                self._attach_scene(child)

    def _register_tree(self, node: Node) -> None:
        for item in node.walk():
            if item.full_id in self._index and self._index[item.full_id] is not item:
                raise ValueError(f"Duplicate scene id: {item.full_id}")
            self._index[item.full_id] = item

    def resolve_anchor(self, reference: str) -> tuple[Node, Point]:
        if reference in self._index:
            node = self[reference]
            point = node.anchor("center")
            assert isinstance(point, Point)
            return node, point
        parts = reference.split(".")
        for index in range(len(parts) - 1, 0, -1):
            node_id = ".".join(parts[:index])
            anchor_name = ".".join(parts[index:])
            if node_id not in self._index:
                continue
            node = self[node_id]
            try:
                point = node.anchor(anchor_name)
            except KeyError:
                continue
            assert isinstance(point, Point)
            return node, point
        raise KeyError(f"Cannot resolve node/anchor reference {reference!r}")

    def place(self, node_id: str) -> Placement:
        return Placement(self, node_id)

    def constrain(
        self,
        source: str,
        *,
        horizontally_aligned_with: str | None = None,
        vertically_aligned_with: str | None = None,
        distance_from: str | None = None,
        value: float | None = None,
        offset_from: str | None = None,
        offset: Point | tuple[float, float] | None = None,
        inside: str | None = None,
        padding: float = 0,
        minimum_gap_from: str | None = None,
        gap: float | None = None,
        axis: str = "y",
        direction: int = 1,
        parallel_to: str | None = None,
        perpendicular_to: str | None = None,
    ) -> Constraint:
        choices = sum(
            option is not None
            for option in (
                horizontally_aligned_with,
                vertically_aligned_with,
                distance_from,
                offset_from,
                inside,
                minimum_gap_from,
                parallel_to,
                perpendicular_to,
            )
        )
        if choices != 1:
            raise ValueError("Specify exactly one constraint relationship")
        if horizontally_aligned_with:
            constraint: Constraint = AlignConstraint(
                source, horizontally_aligned_with, "x"
            )
        elif vertically_aligned_with:
            constraint = AlignConstraint(source, vertically_aligned_with, "y")
        elif distance_from:
            if value is None:
                raise ValueError("distance_from requires value")
            constraint = DistanceConstraint(source, distance_from, value)
        elif offset_from:
            if offset is None:
                raise ValueError("offset_from requires offset")
            constraint = OffsetConstraint(source, offset_from, Point.coerce(offset))
        elif inside:
            constraint = InsideConstraint(source, inside, padding)
        elif minimum_gap_from:
            if gap is None:
                raise ValueError("minimum_gap_from requires gap")
            constraint = MinimumGapConstraint(
                source,
                minimum_gap_from,
                axis,
                gap,
                1 if direction >= 0 else -1,
            )
        elif parallel_to:
            constraint = ParallelConstraint(source, parallel_to)
        else:
            assert perpendicular_to is not None
            constraint = ParallelConstraint(source, perpendicular_to, True)
        return self.constraints.add(constraint)

    def solve_constraints(self, **kwargs: Any) -> SolveReport:
        return self.constraints.solve(self, **kwargs)

    def relate(
        self,
        kind: str,
        source: str,
        target: str | tuple[str, ...],
        **parameters: Any,
    ) -> Relation:
        if source not in self:
            raise KeyError(source)
        targets = target if isinstance(target, tuple) else (target,)
        for target_id in targets:
            if target_id not in self:
                raise KeyError(target_id)
        relation = Relation(kind, source, target, parameters)
        self.relations.append(relation)
        self[source].dependencies.update(targets)
        return relation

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
    ) -> list[NodeType]:
        candidates: Iterable[Node] = self.nodes
        if tag is not None:
            candidates = (node for node in candidates if tag in node.tags)
        if type is not None:
            candidates = (node for node in candidates if isinstance(node, type))
        if role is not None:
            candidates = (node for node in candidates if node.role == role)
        if name_contains is not None:
            lowered = name_contains.lower()
            candidates = (
                node for node in candidates if lowered in node.full_id.lower()
            )
        if inside is not None:
            container = self[inside].bounds
            candidates = (
                node
                for node in candidates
                if node.full_id != inside and container.contains_bounds(node.bounds)
            )
        if overlapping is not None:
            target = self[overlapping].bounds
            candidates = (
                node
                for node in candidates
                if node.full_id != overlapping and target.intersects(node.bounds)
            )
        if near is not None:
            if radius is None:
                raise ValueError("near query requires radius")
            target_center = self[near].bounds.center
            candidates = (
                node
                for node in candidates
                if node.bounds.center.distance_to(target_center) <= radius
            )
        return cast(list[NodeType], list(candidates))

    def query(self, expression: str) -> list[Node]:
        """Evaluate a restricted, deterministic natural-language spatial query."""
        lowered = " ".join(expression.lower().split())
        tag = None
        for candidate in sorted(
            {tag for node in self.nodes for tag in node.tags},
            key=len,
            reverse=True,
        ):
            if candidate.lower() in lowered:
                tag = candidate
                break
        inside = _mentioned_node(lowered, "inside", self._index)
        overlapping = _mentioned_node(lowered, "overlapping", self._index)
        near = _mentioned_node(lowered, "near", self._index)
        role = next(
            (
                candidate
                for candidate in ("structural", "detail", "guide")
                if candidate in lowered
            ),
            None,
        )
        results: list[Node] = self.find(
            tag=tag,
            inside=inside,
            overlapping=overlapping,
            near=near,
            radius=50 if near else None,
            role=role,
        )
        if "above " in lowered:
            target_id = _mentioned_node(lowered, "above", self._index)
            if target_id:
                results = [
                    node
                    for node in results
                    if node.bounds.bottom <= self[target_id].bounds.top
                ]
        if "below " in lowered:
            target_id = _mentioned_node(lowered, "below", self._index)
            if target_id:
                results = [
                    node
                    for node in results
                    if node.bounds.top >= self[target_id].bounds.bottom
                ]
        if "dark" in lowered:
            results = [
                node
                for node in results
                if _is_dark(
                    str(node.style.get("stroke", node.style.get("fill", "#ffffff")))
                )
            ]
        return results

    def measure(
        self,
        kind: str,
        first: str,
        second: str | None = None,
    ) -> float:
        if kind == "overlap":
            if second is None:
                raise ValueError("overlap requires two node ids")
            overlap = self[first].bounds.intersection(self[second].bounds)
            return overlap.area if overlap else 0.0
        if kind == "overlap_ratio":
            if second is None:
                raise ValueError("overlap_ratio requires two node ids")
            return self[first].bounds.overlap_ratio(self[second].bounds)
        if kind == "area":
            node = self[first]
            return float(
                getattr(node, "area", polygon_area(getattr(node, "points", ())))
            )
        if kind == "length":
            node = self[first]
            if hasattr(node, "length"):
                return float(node.length)
            geometry = node.geometry_dict()
            if "start" in geometry and "end" in geometry:
                return Point.coerce(geometry["start"]).distance_to(
                    Point.coerce(geometry["end"])
                )
            return 0.0
        if kind == "containment":
            if second is None:
                raise ValueError("containment requires two node ids")
            return (
                1.0 if self[second].bounds.contains_bounds(self[first].bounds) else 0.0
            )
        first_node, first_point = self.resolve_anchor(first)
        if second is None:
            if kind == "angle":
                geometry = first_node.geometry_dict()
                if "start" in geometry and "end" in geometry:
                    start = Point.coerce(geometry["start"])
                    end = Point.coerce(geometry["end"])
                    return degrees(atan2(end.y - start.y, end.x - start.x))
            raise ValueError(f"{kind} requires two references")
        _, second_point = self.resolve_anchor(second)
        if kind == "distance":
            return first_point.distance_to(second_point)
        if kind == "angle":
            return degrees(first_point.angle_to(second_point))
        raise ValueError(f"Unknown measurement kind {kind!r}")

    def inspect(
        self,
        target: str | list[str] | None = None,
        *,
        detail: str = "summary",
        structured: bool = False,
    ) -> str | dict[str, Any]:
        if structured:
            return self.inspector.structured(target, detail=detail)
        return self.inspector.text(target, detail=detail)

    def occupancy(
        self,
        region: str | None = None,
        *,
        resolution: tuple[int, int] = (12, 12),
    ) -> str:
        return self.inspector.occupancy(region, resolution=resolution)

    def proportions(self, target: str) -> dict[str, float]:
        return self.inspector.proportions(target)

    def validate(self) -> list[ValidationIssue]:
        return self.inspector.validate()

    def composition(self) -> dict[str, Any]:
        from .composition import composition_report

        return composition_report(self)

    def view(self, targets: str | list[str]) -> SceneView:
        return SceneView(self, [targets] if isinstance(targets, str) else targets)

    def render_svg(self, path: str | Path | None = None) -> str:
        return render_svg(self, path)

    def render_blueprint(self, path: str | Path | None = None) -> str:
        return render_blueprint(self, path)

    def render_pdf(self, path: str | Path | None = None) -> bytes:
        return render_pdf(self, path)

    def render_raster(
        self,
        path: str | Path | None = None,
        *,
        scale: float = 1.0,
        background: str = "transparent",
        include_guides: bool = False,
        roles: set[str] | None = None,
    ) -> RasterImage:
        return render_raster(
            self,
            path,
            scale=scale,
            background=background,
            include_guides=include_guides,
            roles=roles,
        )

    def render_canvas(self) -> dict[str, Any]:
        return canvas_document(self)

    def dependencies(self, node_id: str, *, transitive: bool = True) -> set[str]:
        node = self[node_id]
        result = set(node.dependencies)
        if transitive:
            pending = list(result)
            while pending:
                dependency = pending.pop()
                if dependency not in self:
                    continue
                for nested in self[dependency].dependencies:
                    if nested not in result:
                        result.add(nested)
                        pending.append(nested)
        return result

    def edit(self, label: str, *, allow_invalid: bool = False) -> _EditSession:
        return _EditSession(self, label, allow_invalid=allow_invalid)

    def apply_patch(
        self,
        patch: dict[str, Any],
        *,
        dry_run: bool = False,
        allow_invalid: bool = False,
    ) -> PatchResult:
        from .patching import apply_patch

        return apply_patch(
            self,
            patch,
            dry_run=dry_run,
            allow_invalid=allow_invalid,
        )

    def snapshot(self, name: str) -> None:
        self._snapshots[name] = self._capture_state()

    def restore(self, name: str) -> None:
        try:
            state = self._snapshots[name]
        except KeyError as exc:
            raise KeyError(f"No snapshot {name!r}") from exc
        self._restore_state(state)

    def diff(self, before: str, after: str) -> SceneDiff:
        try:
            first = self._snapshots[before]
            second = self._snapshots[after]
        except KeyError as exc:
            raise KeyError(f"Unknown snapshot in diff: {exc.args[0]}") from exc
        return _diff_states(first, second, f"{before} -> {after}")

    def visual_diff(
        self,
        before: str,
        after: str,
        *,
        path: str | Path | None = None,
        scale: float = 1.0,
    ) -> VisualDiffReport:
        try:
            first = self._snapshots[before]
            second = self._snapshots[after]
        except KeyError as exc:
            raise KeyError(f"Unknown snapshot in visual diff: {exc.args[0]}") from exc
        first_image = self._scene_for_state(first).render_raster(scale=scale)
        second_image = self._scene_for_state(second).render_raster(scale=scale)
        ratio, image = first_image.difference(second_image)
        if path is not None:
            image.save_png(path)
        structural = _diff_states(first, second, f"{before} -> {after}")
        return VisualDiffReport(
            before,
            after,
            ratio,
            structural,
            tuple(sorted(structural.changed)),
            image,
        )

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._capture_state())
        self._restore_state(self._undo.pop())
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._capture_state())
        self._restore_state(self._redo.pop())
        return True

    def _capture_state(self) -> _SceneState:
        return _SceneState(
            self._clone_root(self.root),
            deepcopy(self.constraints),
            deepcopy(self.relations),
        )

    def _restore_state(self, state: _SceneState) -> None:
        self.root = self._clone_root(state.root)
        self.constraints = deepcopy(state.constraints)
        self.relations = deepcopy(state.relations)
        self.root.parent = None
        self.rebuild_index()
        self.inspector = Inspector(self)

    def _scene_for_state(self, state: _SceneState) -> Scene:
        scene = Scene(self.width, self.height, id=self.id)
        scene._restore_state(state)
        return scene

    @staticmethod
    def _clone_root(root: Group) -> Group:
        nodes = list(root.walk())
        scenes = [node.scene for node in nodes]
        try:
            for node in nodes:
                node.scene = None
            clone = deepcopy(root)
        finally:
            for node, scene in zip(nodes, scenes, strict=True):
                node.scene = scene
        return clone

    def to_dict(self) -> dict[str, Any]:
        from .serialization import scene_to_dict

        return scene_to_dict(self)

    def save(self, path: str | Path) -> None:
        from .serialization import save_scene

        save_scene(self, path)

    @classmethod
    def load(cls, path: str | Path) -> Scene:
        from .serialization import load_scene

        return load_scene(path)


class _EditSession(AbstractContextManager["_EditSession"]):
    def __init__(
        self,
        scene: Scene,
        label: str,
        *,
        allow_invalid: bool = False,
    ) -> None:
        self.scene = scene
        self.label = label
        self.allow_invalid = allow_invalid
        self.before: _SceneState | None = None
        self.diff: SceneDiff | None = None
        self.result: EditResult | None = None

    def __enter__(self) -> _EditSession:
        self.before = self.scene._capture_state()
        return self

    def __getitem__(self, node_id: str) -> Node:
        return self.scene[node_id]

    def __exit__(
        self,
        exception_type: Any,
        exception: Any,
        traceback: Any,
    ) -> Literal[False]:
        assert self.before is not None
        if exception_type is not None:
            self.scene._restore_state(self.before)
            return False
        try:
            solve_report = self.scene.solve_constraints()
            issues = tuple(self.scene.validate())
        except Exception:
            self.scene._restore_state(self.before)
            raise
        after = self.scene._capture_state()
        self.diff = _diff_states(self.before, after, self.label)
        errors = tuple(issue for issue in issues if issue.is_error)
        reason = None
        if not solve_report.converged:
            reason = (
                f"Constraint solver did not converge after "
                f"{solve_report.iterations} iterations"
            )
        elif errors:
            reason = f"Validation failed with {len(errors)} error(s)"
        if reason is not None and not self.allow_invalid:
            rejected = EditResult(
                self.label,
                False,
                self.diff,
                solve_report,
                issues,
                reason,
            )
            self.result = rejected
            self.scene.last_edit = rejected
            self.scene._restore_state(self.before)
            raise EditRejectedError(rejected)
        self.result = EditResult(
            self.label,
            True,
            self.diff,
            solve_report,
            issues,
            reason,
        )
        self.scene.last_edit = self.result
        self.scene.last_diff = self.diff
        self.scene._undo.append(self.before)
        self.scene._redo.clear()
        return False


def _diff_states(before: _SceneState, after: _SceneState, label: str) -> SceneDiff:
    before_nodes = _flatten_state(before.root)
    after_nodes = _flatten_state(after.root)
    before_ids = set(before_nodes)
    after_ids = set(after_nodes)
    changed = {
        node_id: (before_nodes[node_id], after_nodes[node_id])
        for node_id in sorted(before_ids & after_ids)
        if before_nodes[node_id] != after_nodes[node_id]
    }
    return SceneDiff(
        label=label,
        added=tuple(sorted(after_ids - before_ids)),
        removed=tuple(sorted(before_ids - after_ids)),
        changed=changed,
    )


def _flatten_state(root: Group) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for node in root.walk(include_self=False):
        data = node.to_dict(recursive=False)
        data.pop("full_id", None)
        result[node.full_id] = data
    return result


def _mentioned_node(
    expression: str,
    keyword: str,
    index: dict[str, Node],
) -> str | None:
    if keyword not in expression:
        return None
    suffix = expression.split(keyword, 1)[1].strip()
    for node_id in sorted(index, key=len, reverse=True):
        if node_id.lower() in suffix or node_id.split(".")[-1].lower() in suffix:
            return node_id
    return None


def _is_dark(color: str) -> bool:
    value = color.strip().lower()
    if value.startswith("#"):
        raw = value[1:]
        if len(raw) == 3:
            raw = "".join(character * 2 for character in raw)
        if len(raw) >= 6:
            red, green, blue = (int(raw[index : index + 2], 16) for index in (0, 2, 4))
            return red * 0.299 + green * 0.587 + blue * 0.114 < 128
    return value in {"black", "navy", "maroon", "purple"}
