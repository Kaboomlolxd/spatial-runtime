from __future__ import annotations

import argparse
import json
import runpy
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .drawing_cli import add_drawing_parser, run_drawing
from .runner import ReactiveRunner
from .scene import Scene


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="spatial",
        description="Run and inspect persistent semantic drawing scenes.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Execute a Python scene file")
    run_parser.add_argument("source", type=Path)
    run_parser.add_argument("--out", type=Path, help="Write the final SVG")
    run_parser.add_argument(
        "--blueprint",
        type=Path,
        help="Write an annotated blueprint SVG",
    )
    run_parser.add_argument("--png", type=Path, help="Write a deterministic PNG")
    run_parser.add_argument("--pdf", type=Path, help="Write a vector PDF")
    run_parser.add_argument(
        "--canvas",
        type=Path,
        help="Write a JSON canvas-command stream",
    )
    run_parser.add_argument(
        "--inspect",
        action="store_true",
        help="Print the compact spatial tree",
    )
    run_parser.add_argument(
        "--inspect-json",
        type=Path,
        help="Write full structured scene inspection JSON",
    )
    run_parser.add_argument(
        "--occupancy",
        action="store_true",
        help="Print a 12×12 token-efficient occupancy map",
    )
    watch_parser = subparsers.add_parser(
        "watch", help="Reactively rerun a scene when its source changes"
    )
    watch_parser.add_argument("source", type=Path)
    watch_parser.add_argument("--out-dir", type=Path, default=Path("spatial-out"))
    watch_parser.add_argument("--interval", type=float, default=0.5)
    watch_parser.add_argument(
        "--debounce",
        type=float,
        default=0.2,
        help="Wait for source changes to settle before rebuilding",
    )
    watch_parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single reactive pass instead of waiting",
    )

    cycle_parser = subparsers.add_parser(
        "cycle", help="Run the complete construct/render/inspect feedback cycle"
    )
    cycle_parser.add_argument("source", type=Path)
    cycle_parser.add_argument("--out-dir", type=Path, default=Path("spatial-out"))
    studio_parser = subparsers.add_parser(
        "studio", help="Open the experimental local scene inspector"
    )
    studio_parser.add_argument("source", type=Path)
    studio_parser.add_argument("--host", default="127.0.0.1")
    studio_parser.add_argument("--port", type=int, default=8765)
    studio_parser.add_argument("--debounce", type=float, default=0.2)
    studio_parser.add_argument(
        "--open",
        dest="open_browser",
        action="store_true",
        help="Open Studio in the default browser",
    )
    add_drawing_parser(subparsers)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    arguments = parser.parse_args(argv)
    if arguments.command == "draw":
        return run_drawing(arguments, parser)
    if arguments.command == "run":
        scene = load_scene(arguments.source)
        if arguments.out:
            scene.render_svg(arguments.out)
            print(f"Rendered {arguments.out}")
        if arguments.blueprint:
            scene.render_blueprint(arguments.blueprint)
            print(f"Blueprint {arguments.blueprint}")
        if arguments.png:
            scene.render_raster(arguments.png)
            print(f"Raster {arguments.png}")
        if arguments.pdf:
            scene.render_pdf(arguments.pdf)
            print(f"PDF {arguments.pdf}")
        if arguments.canvas:
            arguments.canvas.parent.mkdir(parents=True, exist_ok=True)
            arguments.canvas.write_text(
                json.dumps(scene.render_canvas(), indent=2),
                encoding="utf-8",
            )
            print(f"Canvas {arguments.canvas}")
        if arguments.inspect:
            print(scene.inspect(detail="full"))
        if arguments.inspect_json:
            output = arguments.inspect_json
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(
                json.dumps(scene.inspect(detail="full", structured=True), indent=2),
                encoding="utf-8",
            )
            print(f"Inspection {output}")
        if arguments.occupancy:
            print(scene.occupancy())
        if not any(
            (
                arguments.out,
                arguments.blueprint,
                arguments.png,
                arguments.pdf,
                arguments.canvas,
                arguments.inspect,
                arguments.inspect_json,
                arguments.occupancy,
            )
        ):
            print(scene.inspect())
        return 0
    if arguments.command == "watch":
        runner = ReactiveRunner(
            arguments.source,
            output_dir=arguments.out_dir,
            debounce=arguments.debounce,
        )
        limit = 1 if arguments.once else None
        for report in runner.watch(
            interval=arguments.interval,
            render=("svg", "blueprint", "png", "inspection"),
            max_runs=limit,
        ):
            print(report.text())
        return 0
    if arguments.command == "cycle":
        runner = ReactiveRunner(arguments.source, output_dir=arguments.out_dir)
        feedback = runner.cycle()
        print(json.dumps(feedback, indent=2))
        return 0
    if arguments.command == "studio":
        from .studio import run_studio

        run_studio(
            arguments.source,
            host=arguments.host,
            port=arguments.port,
            open_browser=arguments.open_browser,
            debounce=arguments.debounce,
        )
        return 0
    parser.error(f"Unsupported command: {arguments.command}")
    return 2


def load_scene(source: Path) -> Scene:
    if not source.exists():
        raise FileNotFoundError(source)
    namespace: dict[str, Any] = runpy.run_path(str(source))
    scene = namespace.get("scene")
    if scene is None and callable(namespace.get("build_scene")):
        scene = namespace["build_scene"]()
    if not isinstance(scene, Scene):
        raise TypeError(
            f"{source} must expose a module-level Scene named 'scene' "
            "or a build_scene() function"
        )
    return scene


if __name__ == "__main__":
    raise SystemExit(main())
