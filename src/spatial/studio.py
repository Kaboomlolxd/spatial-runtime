from __future__ import annotations

import json
import webbrowser
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from queue import Empty, Queue
from threading import RLock, Thread
from typing import Any
from urllib.parse import parse_qs, urlparse

from .patching import PatchResult, PatchSchemaError
from .runner import ReactiveReport, ReactiveRunner
from .scene import Scene


class StudioSession:
    def __init__(self, source: str | Path, *, debounce: float = 0.2) -> None:
        self.source = Path(source).resolve()
        self.runner = ReactiveRunner(
            self.source,
            output_dir=self.source.parent / ".spatial-studio",
            debounce=debounce,
        )
        self.lock = RLock()
        self.scene: Scene | None = None
        self.last_report: ReactiveReport | None = None
        self.last_patch: PatchResult | None = None
        self.last_diff_png: bytes | None = None
        self.last_changed_pixel_ratio: float | None = None
        self._subscribers: list[Queue[dict[str, Any]]] = []
        self._watch_thread: Thread | None = None
        self.reload()

    def reload(self) -> ReactiveReport:
        with self.lock:
            report = self.runner.run_once(
                render=("svg", "blueprint", "png", "inspection")
            )
            self.last_report = report
            if report.scene is not None and report.error is None:
                self.scene = report.scene
                self.scene._undo.clear()
                self.scene._redo.clear()
                self.last_patch = None
                self.last_diff_png = None
                self.last_changed_pixel_ratio = None
            self.publish(
                "source",
                {
                    "ok": report.error is None,
                    "error": report.error.to_dict() if report.error else None,
                },
            )
            return report

    def start_watch(self) -> None:
        if self._watch_thread is not None:
            return

        def watch() -> None:
            for report in self.runner.watch(
                interval=0.1,
                render=("svg", "blueprint", "png", "inspection"),
            ):
                with self.lock:
                    self.last_report = report
                    if report.scene is not None and report.error is None:
                        self.scene = report.scene
                        self.last_patch = None
                        self.last_diff_png = None
                        self.last_changed_pixel_ratio = None
                    self.publish(
                        "source",
                        {
                            "ok": report.error is None,
                            "error": (report.error.to_dict() if report.error else None),
                        },
                    )

        self._watch_thread = Thread(
            target=watch,
            name="spatial-studio-watch",
            daemon=True,
        )
        self._watch_thread.start()

    def apply_patch(
        self, patch: dict[str, Any], *, dry_run: bool = False
    ) -> PatchResult:
        with self.lock:
            scene = self.require_scene()
            before = None if dry_run else scene.render_raster()
            result = scene.apply_patch(patch, dry_run=dry_run)
            if not dry_run:
                self.last_patch = result
                if result.applied and before is not None:
                    ratio, image = before.difference(scene.render_raster())
                    self.last_changed_pixel_ratio = ratio
                    self.last_diff_png = image.to_png()
                self.publish(
                    "patch",
                    {
                        "applied": result.applied,
                        "changed_nodes": sorted(result.edit.diff.changed),
                    },
                )
            return result

    def undo(self) -> bool:
        with self.lock:
            changed = self.require_scene().undo()
            if changed:
                self.publish("history", {"action": "undo"})
            return changed

    def redo(self) -> bool:
        with self.lock:
            changed = self.require_scene().redo()
            if changed:
                self.publish("history", {"action": "redo"})
            return changed

    def status(self) -> dict[str, Any]:
        with self.lock:
            report = self.last_report
            scene = self.scene
            edit = scene.last_edit if scene else None
            return {
                "source": str(self.source),
                "ready": scene is not None,
                "error": (
                    report.error.to_dict()
                    if report is not None and report.error is not None
                    else None
                ),
                "can_undo": bool(scene and scene._undo),
                "can_redo": bool(scene and scene._redo),
                "validation": [
                    {
                        "severity": issue.severity,
                        "node_id": issue.node_id,
                        "message": issue.message,
                    }
                    for issue in (scene.validate() if scene else ())
                ],
                "last_edit": _edit_document(edit) if edit else None,
                "changed_pixel_ratio": self.last_changed_pixel_ratio,
                "composition": scene.composition() if scene else None,
            }

    def subscribe(self) -> Queue[dict[str, Any]]:
        queue: Queue[dict[str, Any]] = Queue()
        with self.lock:
            self._subscribers.append(queue)
        return queue

    def unsubscribe(self, queue: Queue[dict[str, Any]]) -> None:
        with self.lock:
            if queue in self._subscribers:
                self._subscribers.remove(queue)

    def publish(self, event: str, data: dict[str, Any]) -> None:
        message = {"event": event, "data": data}
        for subscriber in tuple(self._subscribers):
            subscriber.put(message)

    def require_scene(self) -> Scene:
        if self.scene is None:
            raise RuntimeError("No valid scene is loaded")
        return self.scene


class StudioServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        session: StudioSession,
    ) -> None:
        self.session = session
        super().__init__(address, StudioRequestHandler)


class StudioRequestHandler(BaseHTTPRequestHandler):
    server: StudioServer

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path == "/api/status":
                self._json(self.server.session.status())
            elif path == "/api/scene":
                self._json(self.server.session.require_scene().to_dict())
            elif path == "/api/canvas":
                self._json(self.server.session.require_scene().render_canvas())
            elif path == "/api/inspection":
                self._json(
                    self.server.session.require_scene().inspect(
                        detail="full", structured=True
                    )
                )
            elif path == "/api/svg":
                blueprint = parse_qs(parsed.query).get("blueprint") == ["1"]
                scene = self.server.session.require_scene()
                svg_content = (
                    scene.render_blueprint() if blueprint else scene.render_svg()
                )
                self._send(
                    HTTPStatus.OK,
                    svg_content.encode(),
                    "image/svg+xml; charset=utf-8",
                )
            elif path == "/api/diff.png":
                diff_content = self.server.session.last_diff_png
                if diff_content is None:
                    self._error(HTTPStatus.NOT_FOUND, "No visual diff is available")
                else:
                    self._send(HTTPStatus.OK, diff_content, "image/png")
            elif path == "/api/export":
                export_content = json.dumps(
                    self.server.session.require_scene().to_dict(),
                    indent=2,
                    ensure_ascii=False,
                ).encode()
                self._send(
                    HTTPStatus.OK,
                    export_content,
                    "application/json; charset=utf-8",
                    {"Content-Disposition": 'attachment; filename="scene.json"'},
                )
            elif path == "/api/events":
                self._events()
            elif path in {"/", "/index.html"}:
                self._asset("index.html", "text/html; charset=utf-8")
            elif path == "/app.js":
                self._asset("app.js", "text/javascript; charset=utf-8")
            elif path == "/core.js":
                self._asset("core.js", "text/javascript; charset=utf-8")
            elif path == "/styles.css":
                self._asset("styles.css", "text/css; charset=utf-8")
            else:
                self._error(HTTPStatus.NOT_FOUND, f"Unknown Studio path {path}")
        except Exception as exc:
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            if path in {"/api/patch", "/api/preview"}:
                patch = self._read_json()
                result = self.server.session.apply_patch(
                    patch, dry_run=path == "/api/preview"
                )
                self._json(_patch_document(result))
            elif path == "/api/undo":
                self._json({"changed": self.server.session.undo()})
            elif path == "/api/redo":
                self._json({"changed": self.server.session.redo()})
            elif path == "/api/reload":
                report = self.server.session.reload()
                self._json(
                    {
                        "ok": report.error is None,
                        "error": report.error.to_dict() if report.error else None,
                    }
                )
            else:
                self._error(HTTPStatus.NOT_FOUND, f"Unknown Studio path {path}")
        except (PatchSchemaError, KeyError, TypeError, ValueError) as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except Exception as exc:
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("Invalid Content-Length") from exc
        if length <= 0 or length > 2_000_000:
            raise ValueError("Request body must be between 1 byte and 2 MB")
        data = json.loads(self.rfile.read(length).decode())
        if not isinstance(data, dict):
            raise ValueError("Request JSON must be an object")
        return data

    def _json(self, data: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
        self._send(
            status,
            json.dumps(data, ensure_ascii=False).encode(),
            "application/json; charset=utf-8",
        )

    def _asset(self, name: str, content_type: str) -> None:
        resource = files("spatial.studio_assets").joinpath(name)
        self._send(HTTPStatus.OK, resource.read_bytes(), content_type)

    def _error(self, status: HTTPStatus, message: str) -> None:
        self._json({"error": message}, status)

    def _send(
        self,
        status: HTTPStatus,
        content: bytes,
        content_type: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            # Browsers routinely cancel stale SVG/diff requests during refresh.
            return

    def _events(self) -> None:
        queue = self.server.session.subscribe()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            self.wfile.write(b"event: ready\ndata: {}\n\n")
            self.wfile.flush()
            while True:
                try:
                    message = queue.get(timeout=15)
                    payload = json.dumps(message["data"], ensure_ascii=False)
                    output = f"event: {message['event']}\ndata: {payload}\n\n".encode()
                except Empty:
                    output = b": keep-alive\n\n"
                self.wfile.write(output)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            self.server.session.unsubscribe(queue)


def create_studio_server(
    source: str | Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    debounce: float = 0.2,
) -> StudioServer:
    session = StudioSession(source, debounce=debounce)
    server = StudioServer((host, port), session)
    session.start_watch()
    return server


def run_studio(
    source: str | Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = False,
    debounce: float = 0.2,
) -> None:
    server = create_studio_server(
        source,
        host=host,
        port=port,
        debounce=debounce,
    )
    actual_host = str(server.server_address[0])
    actual_port = int(server.server_address[1])
    url = f"http://{actual_host}:{actual_port}/"
    print(f"Spatial Studio: {url}")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _edit_document(edit: Any) -> dict[str, Any]:
    return {
        "label": edit.label,
        "committed": edit.committed,
        "reason": edit.reason,
        "solve_report": asdict(edit.solve_report),
        "issues": [asdict(issue) for issue in edit.issues],
        "diff": _diff_document(edit.diff),
    }


def _patch_document(result: PatchResult) -> dict[str, Any]:
    return {
        "label": result.label,
        "applied": result.applied,
        "dry_run": result.dry_run,
        "edit": _edit_document(result.edit),
        "canvas": result.canvas,
    }


def _diff_document(diff: Any) -> dict[str, Any]:
    return {
        "label": diff.label,
        "added": list(diff.added),
        "removed": list(diff.removed),
        "changed": sorted(diff.changed),
    }
