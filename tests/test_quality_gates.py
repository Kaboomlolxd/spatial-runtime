import importlib.util
import json
import math
import unittest
from hashlib import sha256

from spatial import Circle, Rect, Scene, Text, load_schema
from spatial.serialization import scene_from_dict


def _golden_scene() -> Scene:
    scene = Scene(120, 80, id="golden")
    scene.add(
        Rect(
            5,
            5,
            30,
            20,
            id="panel",
            style={"fill": "#112233", "stroke": "#ffffff"},
        )
    )
    scene.add(Circle((70, 35), 12, id="dot", style={"fill": "#ff3366"}))
    scene.add(
        Text(
            "2.0",
            (8, 60),
            id="label",
            font_size=12,
            style={"fill": "#eeeeee"},
        )
    )
    return scene


class QualityGateTests(unittest.TestCase):
    def test_deterministic_render_goldens(self):
        scene = _golden_scene()
        raster = scene.render_raster()
        documents = {
            "svg": scene.render_svg().encode(),
            "blueprint": scene.render_blueprint().encode(),
            # Hash the canonical pixels rather than zlib-compressed PNG bytes.
            # zlib implementations can produce different valid IDAT streams
            # across platforms, even when the rendered pixels are identical.
            "png": bytes(raster.pixels),
            "pdf": scene.render_pdf(),
            "canvas": json.dumps(
                scene.render_canvas(), sort_keys=True, separators=(",", ":")
            ).encode(),
            "inspection": json.dumps(
                scene.inspect(detail="full", structured=True),
                sort_keys=True,
                separators=(",", ":"),
            ).encode(),
        }
        expected = {
            "svg": "abd816404f82eae7c79e4b3be724e235d8e7bba604ee5085e7ab0899552b6fdf",
            "blueprint": "e9aec679b90a8bb90f7f4df0f14ada7109ca11ecea480a5f91f61de3f1586d53",
            "png": "26a57748971fd872a49a8d7785c67a3d70ae24fb8c28b6ad0b457d5d004e4fa3",
            "pdf": "95afb077fbcce4fe5ba3eafcc444fbdc5915ec8cdb3996546dee5b0768510142",
            "canvas": "00b76df75e5792c85dddfddd7ff2ab55e6160130650a5932cbd33c9b0c0d35fb",
            "inspection": "717a81f7979fc6da1f6d42e9f2354820086478c3660026b92dbe3c2482587a98",
        }
        self.assertEqual(
            {name: sha256(value).hexdigest() for name, value in documents.items()},
            expected,
        )

    @unittest.skipUnless(
        importlib.util.find_spec("jsonschema"),
        "jsonschema is an optional development dependency",
    )
    def test_documents_validate_against_packaged_schemas(self):
        from jsonschema import Draft202012Validator

        scene = _golden_scene()
        patch = {
            "schema": "spatial.patch",
            "schema_version": 1,
            "label": "move",
            "operations": [{"op": "move", "target": "dot", "dx": 1, "dy": 0}],
        }
        feedback = {
            "schema": "spatial.feedback",
            "schema_version": 1,
            "workflow": ["construct", "render", "inspect", "patch"],
            "scene": scene.inspect(structured=True),
            "warnings": [],
            "occupancy": scene.occupancy(),
            "rendered": [],
            "written": [],
            "affected_nodes": [],
            "error": None,
        }
        documents = {
            "scene": scene.to_dict(),
            "patch": patch,
            "canvas": scene.render_canvas(),
            "inspection": scene.inspect(detail="full", structured=True),
            "feedback": feedback,
        }
        for name, document in documents.items():
            with self.subTest(schema=name):
                Draft202012Validator(load_schema(name)).validate(document)

    @unittest.skipUnless(
        importlib.util.find_spec("hypothesis"),
        "Hypothesis is an optional development dependency",
    )
    def test_geometry_transform_and_round_trip_properties(self):
        from hypothesis import given, settings
        from hypothesis import strategies as st

        finite = st.floats(
            min_value=-10_000,
            max_value=10_000,
            allow_nan=False,
            allow_infinity=False,
        )
        positive = st.floats(
            min_value=0.01,
            max_value=25,
            allow_nan=False,
            allow_infinity=False,
        )

        @settings(max_examples=50, deadline=None)
        @given(x=finite, y=finite, dx=finite, dy=finite, scale=positive)
        def property_check(x, y, dx, dy, scale):
            scene = Scene(100, 100)
            scene.add(Circle((x, y), 3, id="dot"))
            scene["dot"].move(dx, dy).scale(scale)
            bounds = scene["dot"].bounds
            self.assertTrue(
                all(
                    math.isfinite(value)
                    for value in (
                        bounds.left,
                        bounds.top,
                        bounds.right,
                        bounds.bottom,
                    )
                )
            )
            restored = scene_from_dict(scene.to_dict())
            self.assertEqual(scene.to_dict(), restored.to_dict())
            self.assertGreaterEqual(restored["dot"].bounds.width, 0)

        property_check()


if __name__ == "__main__":
    unittest.main()
