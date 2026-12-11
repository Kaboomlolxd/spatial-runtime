from __future__ import annotations

import importlib
import json
import os
import runpy
import sys
import tempfile
import time
import traceback
from collections.abc import Iterator
from dataclasses import dataclass
from importlib.util import cache_from_source
from pathlib import Path
from types import ModuleType
from typing import Any

from .scene import Scene, SceneDiff, _diff_states


@dataclass(frozen=True, slots=True)
class ReactiveError:
    type: str
    message: str
    traceback: str

    def to_dict(self) -> dict[str, str]:
        return {
            "type": self.type,
            "message": self.message,
            "traceback": self.traceback,
        }


@dataclass(slots=True)
class ReactiveReport:
    scene: Scene | None
    diff: SceneDiff | None
    changed_source: bool
    affected_nodes: tuple[str, ...]
    rendered: tuple[str, ...]
    written: tuple[str, ...] = ()
    error: ReactiveError | None = None

    @property
    def succeeded(self) -> bool:
        return self.error is None and self.scene is not None

    def text(self) -> str:
        lines = ["SOURCE CHANGED" if self.changed_source else "SOURCE LOADED"]
        if self.error is not None:
            lines.append(f"ERROR {self.error.type}: {self.error.message}")
            lines.append("Keeping the last valid scene and artifacts.")
        if self.diff:
            lines.append(str(self.diff))
        if self.affected_nodes:
            lines.append("Affected nodes:")
            lines.extend(f"  - {node_id}" for node_id in self.affected_nodes)
        if self.rendered:
            lines.append("Artifacts:")
            written = set(self.written)
            lines.extend(
                f"  - {path}{' (unchanged)' if path not in written else ''}"
                for path in self.rendered
            )
        return "\n".join(lines)


class ReactiveRunner:
    def __init__(
        self,
        source: str | Path,
        *,
        output_dir: str | Path = "spatial-out",
        debounce: float = 0.2,
    ) -> None:
        self.source = Path(source).resolve()
        self.output_dir = Path(output_dir)
        self.debounce = max(0.0, float(debounce))
        self.previous: Scene | None = None
        self.last_report: ReactiveReport | None = None
        self.last_mtime: int | None = None
        self.dependencies: set[Path] = {self.source}
        self._local_modules: set[str] = set()
        self._stamps: dict[Path, int | None] = {}

    def load(self) -> Scene:
        importlib.invalidate_caches()
        for name in self._local_modules:
            sys.modules.pop(name, None)
        for dependency in self.dependencies:
            if dependency.suffix == ".py":
                try:
                    Path(cache_from_source(str(dependency))).unlink(missing_ok=True)
                except (NotImplementedError, OSError):
                    pass
        source_parent = str(self.source.parent)
        sys.path.insert(0, source_parent)
        try:
            namespace: dict[str, Any] = runpy.run_path(str(self.source))
        finally:
            try:
                sys.path.remove(source_parent)
            except ValueError:
                pass
        scene = namespace.get("scene")
        if scene is None and callable(namespace.get("build_scene")):
            scene = namespace["build_scene"]()
        if not isinstance(scene, Scene):
            raise TypeError(f"{self.source} must expose Scene 'scene' or build_scene()")
        self._discover_local_dependencies()
        return scene

    def run_once(
        self,
        *,
        render: tuple[str, ...] = ("svg", "blueprint", "inspection"),
    ) -> ReactiveReport:
        try:
            current = self.load()
        except Exception as exc:
            self._stamps = self._current_stamps()
            self.last_mtime = self._stamp(self.source)
            report = ReactiveReport(
                self.previous,
                None,
                True,
                (),
                (),
                (),
                ReactiveError(type(exc).__name__, str(exc), traceback.format_exc()),
            )
            self.last_report = report
            return report

        diff = None
        affected: set[str] = set()
        if self.previous is not None:
            diff = _diff_states(
                self.previous._capture_state(),
                current._capture_state(),
                "reactive reload",
            )
            affected.update(diff.added)
            affected.update(diff.removed)
            affected.update(diff.changed)
            reverse_dependencies: dict[str, set[str]] = {}
            for node in current.nodes:
                for dependency in node.dependencies:
                    reverse_dependencies.setdefault(dependency, set()).add(node.full_id)
            pending = list(affected)
            while pending:
                changed = pending.pop()
                for dependent in reverse_dependencies.get(changed, ()):
                    if dependent not in affected:
                        affected.add(dependent)
                        pending.append(dependent)

        self.output_dir.mkdir(parents=True, exist_ok=True)
        rendered: list[str] = []
        written: list[str] = []
        for kind in render:
            artifact = self._render_artifact(current, kind)
            if artifact is None:
                continue
            path, content = artifact
            rendered.append(str(path))
            if _atomic_write_if_changed(path, content):
                written.append(str(path))

        current._undo.clear()
        current._redo.clear()
        self.previous = current
        self._stamps = self._current_stamps()
        self.last_mtime = self._stamp(self.source)
        report = ReactiveReport(
            current,
            diff,
            True,
            tuple(sorted(affected)),
            tuple(rendered),
            tuple(written),
        )
        self.last_report = report
        return report

    def watch(
        self,
        *,
        interval: float = 0.5,
        render: tuple[str, ...] = ("svg", "blueprint", "inspection"),
        max_runs: int | None = None,
    ) -> Iterator[ReactiveReport]:
        interval = max(0.01, float(interval))
        runs = 0
        pending_since: float | None = None
        observed = self._current_stamps()
        if self._stamps and observed != self._stamps:
            pending_since = time.monotonic()
        while max_runs is None or runs < max_runs:
            current = self._current_stamps()
            if not self._stamps:
                report = self.run_once(render=render)
                runs += 1
                observed = self._current_stamps()
                pending_since = None
                yield report
                continue
            if current != observed:
                observed = current
                pending_since = time.monotonic()
            elif current != self._stamps and pending_since is not None:
                if time.monotonic() - pending_since >= self.debounce:
                    report = self.run_once(render=render)
                    runs += 1
                    observed = self._current_stamps()
                    pending_since = None
                    yield report
                    continue
            time.sleep(interval)

    def cycle(self) -> dict[str, Any]:
        report = self.run_once(
            render=("svg", "blueprint", "png", "pdf", "canvas", "inspection")
        )
        scene = report.scene
        feedback = {
            "schema": "spatial.feedback",
            "schema_version": 1,
            "workflow": [
                "construct",
                "render",
                "inspect",
                "reason",
                "patch",
                "diff",
            ],
            "scene": (
                scene.inspect(detail="summary", structured=True) if scene else {}
            ),
            "warnings": (
                [
                    {
                        "severity": issue.severity,
                        "node_id": issue.node_id,
                        "message": issue.message,
                    }
                    for issue in scene.validate()
                ]
                if scene
                else []
            ),
            "occupancy": scene.occupancy() if scene else "",
            "composition": scene.composition() if scene else None,
            "rendered": list(report.rendered),
            "written": list(report.written),
            "affected_nodes": list(report.affected_nodes),
            "error": report.error.to_dict() if report.error else None,
        }
        self.output_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write_if_changed(
            self.output_dir / "feedback.json",
            json.dumps(feedback, indent=2, ensure_ascii=False).encode(),
        )
        return feedback

    def _render_artifact(self, scene: Scene, kind: str) -> tuple[Path, bytes] | None:
        if kind == "svg":
            return self.output_dir / "render.svg", scene.render_svg().encode()
        if kind == "blueprint":
            return (
                self.output_dir / "blueprint.svg",
                scene.render_blueprint().encode(),
            )
        if kind == "png":
            return self.output_dir / "render.png", scene.render_raster().to_png()
        if kind == "pdf":
            return self.output_dir / "render.pdf", scene.render_pdf()
        if kind == "canvas":
            return (
                self.output_dir / "canvas.json",
                json.dumps(
                    scene.render_canvas(), indent=2, ensure_ascii=False
                ).encode(),
            )
        if kind == "inspection":
            return (
                self.output_dir / "inspection.json",
                json.dumps(
                    scene.inspect(detail="full", structured=True),
                    indent=2,
                    ensure_ascii=False,
                ).encode(),
            )
        raise ValueError(f"Unknown render target {kind!r}")

    def _discover_local_dependencies(self) -> None:
        root = self.source.parent
        dependencies = {self.source}
        local_modules: set[str] = set()
        for name, module in tuple(sys.modules.items()):
            path = _module_path(module)
            if path is None or not path.is_relative_to(root):
                continue
            dependencies.add(path)
            if path != self.source:
                local_modules.add(name)
        self.dependencies = dependencies
        self._local_modules = local_modules

    def _current_stamps(self) -> dict[Path, int | None]:
        return {path: self._stamp(path) for path in self.dependencies}

    @staticmethod
    def _stamp(path: Path) -> int | None:
        try:
            return path.stat().st_mtime_ns
        except OSError:
            return None


def _module_path(module: ModuleType | None) -> Path | None:
    raw = getattr(module, "__file__", None)
    if not raw:
        return None
    try:
        path = Path(raw).resolve()
    except OSError:
        return None
    if path.suffix in {".pyc", ".pyo"}:
        source = path.with_suffix(".py")
        if source.exists():
            path = source
    return path


def _atomic_write_if_changed(path: Path, content: bytes) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.exists() and path.read_bytes() == content:
            return False
    except OSError:
        pass
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            handle.write(content)
            temporary = Path(handle.name)
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    return True
