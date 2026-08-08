import json
import tempfile
import unittest
from pathlib import Path

from spatial import Circle, Rect, Scene
from spatial.cli import main
from spatial.runner import ReactiveRunner


def make_scene() -> Scene:
    scene = Scene(120, 100)
    scene.add(Rect(5, 5, 110, 90, id="background", style={"fill": "#fffaf2"}))
    scene.add(Circle((60, 50), 20, id="subject", style={"fill": "#3366ff"}))
    return scene


class RenderingReactiveTests(unittest.TestCase):
    def test_all_render_targets(self):
        scene = make_scene()
        svg = scene.render_svg()
        blueprint = scene.render_blueprint()
        png = scene.render_raster().to_png()
        pdf = scene.render_pdf()
        canvas = scene.render_canvas()
        self.assertIn('data-spatial-id="subject"', svg)
        self.assertIn("subject", blueprint)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertEqual(canvas["schema"], "spatial.canvas")
        self.assertEqual(
            [command["id"] for command in canvas["commands"]],
            ["background", "subject"],
        )

    def test_raster_honors_fill_and_stroke_opacity(self):
        scene = Scene(20, 20)
        scene.add(
            Rect(
                2,
                2,
                16,
                16,
                id="translucent",
                style={
                    "fill": "#ff0000",
                    "fill_opacity": 0.25,
                    "stroke": "none",
                },
            )
        )
        image = scene.render_raster()
        center_alpha = image.pixels[(10 * image.width + 10) * 4 + 3]
        self.assertEqual(center_alpha, 64)

    def test_serialization_history_and_visual_diff(self):
        scene = make_scene()
        scene.relate("centered", "subject", "background")
        scene.snapshot("before")
        with scene.edit("move subject") as edit:
            edit["subject"].move(dx=8)
        scene.snapshot("after")
        report = scene.visual_diff("before", "after")
        self.assertGreater(report.changed_pixel_ratio, 0)
        self.assertIn("subject", report.changed_nodes)
        self.assertTrue(scene.undo())
        self.assertAlmostEqual(scene["subject"].center.x, 60)
        self.assertTrue(scene.redo())
        self.assertAlmostEqual(scene["subject"].center.x, 68)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scene.json"
            scene.save(path)
            restored = Scene.load(path)
            self.assertIn("subject", restored)
            self.assertEqual(restored.relations[0].kind, "centered")

    def test_reactive_cycle_and_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "drawing.py"
            source.write_text(
                "from spatial import Scene, Circle\n"
                "scene = Scene(64, 64)\n"
                "scene.add(Circle((32, 32), 12, id='dot', style={'fill':'#ff0000'}))\n",
                encoding="utf-8",
            )
            output = root / "out"
            feedback = ReactiveRunner(source, output_dir=output).cycle()
            self.assertEqual(feedback["workflow"][-1], "diff")
            for name in (
                "render.svg",
                "blueprint.svg",
                "render.png",
                "render.pdf",
                "canvas.json",
                "inspection.json",
                "feedback.json",
            ):
                self.assertTrue((output / name).exists(), name)
            self.assertEqual(
                main(["watch", str(source), "--out-dir", str(output), "--once"]), 0
            )
            self.assertEqual(main(["cycle", str(source), "--out-dir", str(output)]), 0)
            json.loads((output / "feedback.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
