import unittest

from spatial import (
    Bend,
    Cage,
    Circle,
    Line,
    Path,
    Point,
    Polygon,
    Rect,
    Scene,
    Skeleton,
    Surface,
    Tube,
    intersect,
    subtract,
    union,
    xor,
)


class AdvancedGeometryTests(unittest.TestCase):
    def test_path_differential_geometry_and_derived_tube(self):
        path = Path((10, 50), id="spine").quadratic_to((50, 0), (90, 50))
        self.assertGreater(path.length, 80)
        self.assertAlmostEqual(path.tangent_at(0.5).length, 1)
        self.assertAlmostEqual(
            path.normal_at(0.5).dot(path.tangent_at(0.5)), 0, places=6
        )
        self.assertGreater(abs(path.curvature_at(0.5)), 0)

        skeleton = Skeleton("rig")
        skeleton.joint("root", (20, 80), fixed=True)
        skeleton.connect("root", "elbow", length=40, angle=-45)
        skeleton.connect("elbow", "tip", length=30, angle=0)
        skeleton.pose("elbow", angle=-30)
        tube = Tube.around(
            skeleton, chain=("root", "elbow", "tip"), width_profile=[12, 8, 2]
        )
        self.assertGreater(tube.area, 0)
        self.assertEqual(tube.metadata["geometry_kind"], "tube")

    def test_boolean_regions_and_intersection(self):
        first = Rect(10, 10, 50, 50, id="first")
        second = Rect(35, 35, 50, 50, id="second")
        self.assertEqual(union(first, second).metadata["boolean_operation"], "union")
        self.assertEqual(
            subtract(first, second).metadata["boolean_operation"], "subtract"
        )
        self.assertEqual(xor(first, second).metadata["boolean_operation"], "xor")
        overlap = intersect(first, second)
        self.assertAlmostEqual(overlap.area, 25 * 25)

    def test_modifiers_handles_and_cage(self):
        polygon = Polygon([(20, 20), (80, 20), (80, 80), (20, 80)], id="shape")
        original = polygon.bounds
        polygon.apply(Bend(15))
        self.assertNotEqual(polygon.bounds, original)
        with Cage(polygon) as cage:
            cage["top_right"].move(dx=15)
        self.assertGreater(polygon.bounds.right, original.right)
        handles = polygon.handles()
        self.assertIn("point_00", handles)
        handles["point_00"].move(dx=-5)
        self.assertLess(polygon.points[0].x, 20)

    def test_surface_persists_boundaries_through_transform(self):
        surface = Surface.from_boundaries(
            top=[(0, 0), (100, 0)],
            right=[(100, 0), (100, 100)],
            bottom=[(0, 100), (100, 100)],
            left=[(0, 0), (0, 100)],
            id="surface",
        )
        self.assertEqual(surface.point(0.5, 0.5), Point(50, 50))
        self.assertAlmostEqual(surface.flow(0.5, 0.5).length, 1)
        surface.move(dx=10, dy=5)
        self.assertEqual(surface.point(0.5, 0.5), Point(60, 55))

    def test_constraints_relationships_and_measurements(self):
        scene = Scene(200, 200)
        scene.add(Rect(20, 20, 100, 100, id="container"))
        scene.add(Circle((170, 170), 10, id="dot"))
        scene.constrain("dot", inside="container", padding=5)
        scene.solve_constraints()
        self.assertTrue(scene["container"].bounds.contains_bounds(scene["dot"].bounds))
        scene.add(Line((0, 0), (3, 4), id="line"))
        self.assertAlmostEqual(scene.measure("length", "line"), 5)
        scene.relate("attached", "dot", "container")
        self.assertIn("container", scene.dependencies("dot"))


if __name__ == "__main__":
    unittest.main()
