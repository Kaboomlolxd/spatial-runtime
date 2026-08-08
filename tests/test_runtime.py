from __future__ import annotations

import tempfile
import unittest
from pathlib import Path as FilePath

from spatial import (
    Circle,
    Component,
    Ellipse,
    Frame,
    Line,
    Point,
    Rect,
    Scene,
    layer,
)


class GeometryTests(unittest.TestCase):
    def test_nested_normalized_frame(self) -> None:
        parent = Frame(Point(100, 100), 200, 100)
        child = parent.child(center=(0.5, 0), width=0.25, height=0.5)
        self.assertEqual(child.center, Point(150, 100))
        self.assertEqual(child.width, 50)
        self.assertEqual(child.height, 50)
        self.assertEqual(child.point(-1, -1), Point(125, 75))

    def test_bounds_and_anchors(self) -> None:
        circle = Circle((40, 50), 10, id="iris")
        self.assertEqual(circle.bounds.as_tuple(), (30, 40, 50, 60))
        self.assertEqual(circle.anchor("top"), Point(40, 40))
        circle.anchor("pupil", (42, 51))
        self.assertEqual(circle.anchor("pupil"), Point(42, 51))


class SceneGraphTests(unittest.TestCase):
    def make_scene(self) -> Scene:
        scene = Scene(300, 200)
        scene.group("face", frame=Frame(Point(150, 100), 180, 160))
        scene.add(Circle((110, 80), 12, id="left"), id="face.eyes.left")
        scene.add(Circle((190, 80), 12, id="right"), id="face.eyes.right")
        scene.add(Rect(125, 130, 50, 10, id="mouth", tags={"mouth"}), parent="face")
        return scene

    def test_hierarchical_lookup_and_query(self) -> None:
        scene = self.make_scene()
        self.assertEqual(scene["face.eyes.left"].full_id, "face.eyes.left")
        self.assertEqual(scene.find(tag="mouth")[0].full_id, "face.mouth")
        circles = scene.find(inside="face", type=Circle)
        self.assertEqual({node.id for node in circles}, {"left", "right"})

    def test_relationships_and_constraints(self) -> None:
        scene = self.make_scene()
        scene["face.eyes.left"].move(dy=13)
        scene.constrain(
            "face.eyes.left.center",
            vertically_aligned_with="face.eyes.right.center",
        )
        report = scene.solve_constraints()
        self.assertTrue(report.converged)
        self.assertAlmostEqual(
            scene["face.eyes.left"].center.y,
            scene["face.eyes.right"].center.y,
        )
        scene.place("face.mouth").below("face.eyes.left.center", by=50)
        self.assertAlmostEqual(scene["face.mouth"].center.y, 130)

    def test_measurement_and_occupancy(self) -> None:
        scene = self.make_scene()
        self.assertAlmostEqual(
            scene.measure(
                "distance",
                "face.eyes.left.center",
                "face.eyes.right.center",
            ),
            80,
        )
        occupancy = scene.occupancy("face", resolution=(8, 4))
        self.assertIn("M=face.mouth", occupancy)

    def test_transaction_snapshot_diff_restore_and_undo(self) -> None:
        scene = self.make_scene()
        original_x = scene["face.mouth"].center.x
        scene.snapshot("before")
        with scene.edit("shift mouth") as edit:
            edit["face.mouth"].move(dx=20)
        scene.snapshot("after")
        self.assertIn("face.mouth", scene.diff("before", "after").changed)
        self.assertEqual(scene["face.mouth"].center.x, original_x + 20)
        self.assertTrue(scene.undo())
        self.assertEqual(scene["face.mouth"].center.x, original_x)
        scene.restore("after")
        self.assertEqual(scene["face.mouth"].center.x, original_x + 20)


class ExampleComponent(Component):
    def build(self, ctx) -> None:
        ctx.guides.add(Line((0, 0), (10, 0), id="axis"))

    @layer(z=20)
    def detail(self, ctx) -> None:
        ctx.add(Circle((5, 5), 2, id="detail"))

    @layer(z=10)
    def structure(self, ctx) -> None:
        ctx.add(Rect(0, 0, 10, 10, id="structure"))


class ComponentAndRenderTests(unittest.TestCase):
    def test_component_materializes_layers_in_z_order(self) -> None:
        scene = Scene(100, 100)
        component = scene.add(ExampleComponent(id="example"))
        self.assertEqual(component._materialized_layers, ["structure", "detail"])
        self.assertIn("example.detail", scene)
        self.assertTrue(scene["example.axis"].guide)

    def test_inspection_and_rendering(self) -> None:
        scene = Scene(100, 100)
        scene.add(
            Ellipse(
                (50, 50),
                20,
                30,
                id="head",
                tags={"face"},
                style={"fill": "#f0c0a0"},
            )
        )
        inspection = scene.inspect(detail="full")
        self.assertIn("CANVAS 100 x 100", inspection)
        self.assertIn("head [30,20 -> 70,80]", inspection)
        with tempfile.TemporaryDirectory() as directory:
            svg_path = FilePath(directory) / "scene.svg"
            blueprint_path = FilePath(directory) / "blueprint.svg"
            svg = scene.render_svg(svg_path)
            blueprint = scene.render_blueprint(blueprint_path)
            self.assertTrue(svg_path.exists())
            self.assertIn('data-spatial-id="head"', svg)
            self.assertIn("head", blueprint)


if __name__ == "__main__":
    unittest.main()
