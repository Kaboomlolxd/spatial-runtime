import tempfile
import time
import unittest
from pathlib import Path

from spatial.runner import ReactiveRunner

SCENE_SOURCE = "from helper import build_scene\nscene = build_scene()\n"


def helper_source(x: int) -> str:
    return (
        "from spatial import Circle, Scene\n"
        "def build_scene():\n"
        "    scene = Scene(64, 64)\n"
        f"    scene.add(Circle(({x}, 32), 8, id='dot'))\n"
        "    return scene\n"
    )


class ReactiveRuntimeV2Tests(unittest.TestCase):
    def test_tracks_local_imports_and_recovers_last_good_scene(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "drawing.py"
            helper = root / "helper.py"
            output = root / "out"
            source.write_text(SCENE_SOURCE, encoding="utf-8")
            helper.write_text(helper_source(20), encoding="utf-8")
            runner = ReactiveRunner(source, output_dir=output, debounce=0)

            first = runner.run_once(render=("svg", "canvas", "inspection"))
            self.assertTrue(first.succeeded)
            self.assertIn(helper.resolve(), runner.dependencies)
            self.assertEqual(set(first.rendered), set(first.written))
            self.assertEqual(first.scene["dot"].center.x, 20)

            second = runner.run_once(render=("svg", "canvas", "inspection"))
            self.assertTrue(second.succeeded)
            self.assertEqual(second.written, ())

            helper.write_text(helper_source(42), encoding="utf-8")
            changed = runner.run_once(render=("svg", "canvas", "inspection"))
            self.assertTrue(changed.succeeded)
            self.assertEqual(changed.scene["dot"].center.x, 42)
            self.assertIn("dot", changed.affected_nodes)

            previous_svg = (output / "render.svg").read_bytes()
            source.write_text("this is invalid python !!!", encoding="utf-8")
            failed = runner.run_once(render=("svg",))
            self.assertFalse(failed.succeeded)
            self.assertIs(failed.scene, changed.scene)
            self.assertEqual((output / "render.svg").read_bytes(), previous_svg)
            self.assertIn("keeping the last valid scene", failed.text().lower())

    def test_watch_debounces_and_yields_after_a_change(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "drawing.py"
            helper = root / "helper.py"
            source.write_text(SCENE_SOURCE, encoding="utf-8")
            helper.write_text(helper_source(20), encoding="utf-8")
            runner = ReactiveRunner(source, output_dir=root / "out", debounce=0.01)
            runner.run_once(render=("svg",))
            helper.write_text(helper_source(30), encoding="utf-8")
            started = time.monotonic()
            report = next(runner.watch(interval=0.01, render=("svg",), max_runs=1))
            self.assertLess(time.monotonic() - started, 1)
            self.assertEqual(report.scene["dot"].center.x, 30)


if __name__ == "__main__":
    unittest.main()
