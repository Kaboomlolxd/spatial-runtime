import os
import time
import unittest

from spatial import Circle, Scene

RUN_BENCHMARKS = os.environ.get("SPATIAL_BENCHMARKS") == "1"


def _scene(size: int) -> Scene:
    scene = Scene(2000, 2000, id=f"benchmark-{size}")
    columns = 100
    for index in range(size):
        x = (index % columns) * 18 + 9
        y = (index // columns) * 18 + 9
        scene.add(Circle((x, y), 3, id=f"n{index}"))
    return scene


def _timed(operation):
    started = time.perf_counter()
    operation()
    return time.perf_counter() - started


@unittest.skipUnless(
    RUN_BENCHMARKS,
    "set SPATIAL_BENCHMARKS=1 to run reference performance gates",
)
class RuntimeBenchmarks(unittest.TestCase):
    def test_reference_scene_sizes(self):
        results = {}
        for size in (100, 1_000, 10_000):
            scene = _scene(size)
            results[size] = {
                "inspection": _timed(
                    lambda active=scene: active.inspect(
                        detail="summary",
                        structured=True,
                    )
                ),
                "canvas": _timed(scene.render_canvas),
                "svg": _timed(scene.render_svg),
            }
            if size == 1_000:
                results[size]["edit"] = _timed(
                    lambda active=scene: self._edit_one_node(active)
                )

        self.assertLess(results[1_000]["inspection"], 0.5, results)
        self.assertLess(results[1_000]["canvas"], 0.5, results)
        self.assertLess(results[1_000]["edit"], 0.5, results)
        self.assertLess(results[1_000]["svg"], 1.0, results)
        self.assertLess(results[10_000]["canvas"], 5.0, results)
        self.assertLess(results[10_000]["svg"], 5.0, results)

    @staticmethod
    def _edit_one_node(scene: Scene) -> None:
        with scene.edit("benchmark move"):
            scene["n0"].move(1, 1)


if __name__ == "__main__":
    unittest.main()
