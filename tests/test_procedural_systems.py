import unittest

from spatial import (
    AttractorField,
    Bounds,
    Circle,
    CompositeField,
    DirectionField,
    Grammar,
    GravityField,
    NoiseField,
    Pattern,
    Perspective,
    Point,
    Polygon,
    Rect,
    cluster,
    grid_inside,
    radial_repeat,
    scatter_inside,
    variation,
)


class ProceduralSystemTests(unittest.TestCase):
    def test_seeded_variation_and_scatter_are_reproducible(self):
        with variation("same") as first:
            values_a = [first.uniform(0, 1) for _ in range(4)]
        with variation("same") as second:
            values_b = [second.uniform(0, 1) for _ in range(4)]
        self.assertEqual(values_a, values_b)

        region = Rect(0, 0, 100, 100, id="region")
        template = Circle((0, 0), 2, id="seed")
        first_scatter = scatter_inside(template, region, count=8, seed="fixed")
        second_scatter = scatter_inside(template, region, count=8, seed="fixed")
        self.assertEqual(
            [node.center.as_tuple() for node in first_scatter.children],
            [node.center.as_tuple() for node in second_scatter.children],
        )

    def test_distributions(self):
        region = Polygon([(0, 0), (80, 0), (80, 80), (0, 80)], id="region")
        template = Circle((0, 0), 2, id="dot")
        self.assertEqual(
            len(grid_inside(template, region, spacing=(20, 20)).children), 16
        )
        self.assertEqual(
            len(radial_repeat(template, center=(50, 50), radius=20, count=7).children),
            7,
        )
        self.assertEqual(
            len(
                cluster(template, center=(50, 50), radius=20, count=6, seed=1).children
            ),
            6,
        )

    def test_fields_trace_deterministically(self):
        direction = DirectionField().at((0, 0)).direction(0)
        trace = direction.trace((0, 0), steps=4, step_size=5)
        self.assertEqual(trace.points[-1], Point(20, 0))
        composite = CompositeField(GravityField(), AttractorField(Point(0, 0), 0.5))
        self.assertEqual(len(composite.trace((20, 20), steps=3).points), 4)
        noise = NoiseField(seed="field")
        self.assertEqual(noise.sample(Point(10, 10)), noise.sample(Point(10, 10)))

    def test_grammar_pattern_and_perspective(self):
        tree = (
            Grammar("tree")
            .split(angle=30, branches=2)
            .shrink(0.7)
            .repeat(depth=3)
            .generate(start=(50, 100), length=30)
        )
        self.assertEqual(len(tree.children), 7)
        pattern = (
            Pattern()
            .repeat_rows(3, 4)
            .offset_alternate_rows(0.5)
            .follow_surface("cloth")
        )
        tiles = pattern.generate(Bounds(0, 0, 100, 100), cell_size=(10, 10))
        self.assertEqual(len(tiles.children), 12)
        self.assertEqual(tiles.metadata["target_surface"], "cloth")
        perspective = Perspective.two_point(
            horizon_y=30, left_vp=(-100, 30), right_vp=(200, 30)
        )
        box = perspective.box(origin=(50, 100), width=40, depth=100, height=30)
        self.assertEqual({child.id for child in box.children}, {"front", "side", "top"})


if __name__ == "__main__":
    unittest.main()
