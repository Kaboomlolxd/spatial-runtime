import json
import tempfile
import unittest
from pathlib import Path as FilePath

from spatial import (
    Bundle,
    Circle,
    Component,
    CompoundRegion,
    EditRejectedError,
    Ellipse,
    Envelope,
    Frame,
    FrozenComponent,
    Hull,
    LayerGroup,
    Line,
    PatchSchemaError,
    Path,
    Point,
    Polygon,
    Polyline,
    Rect,
    Ribbon,
    Scene,
    SceneEncodeError,
    SceneSchemaError,
    Skeleton,
    StrokeRegion,
    Surface,
    Text,
    Tube,
)
from spatial.node import Node
from spatial.serialization import (
    load_scene,
    node_to_dict,
    scene_from_dict,
    scene_to_dict,
)


class DemoComponent(Component):
    def build(self, ctx) -> None:
        ctx.add(Circle((12, 12), 4, id="dot"))


class UnsupportedNode(Node):
    @property
    def bounds(self):
        return Rect(0, 0, 1, 1, id="bounds").bounds

    def _translate_geometry(self, dx, dy):
        return None

    def _scale_geometry(self, sx, sy, pivot):
        return None

    def _rotate_geometry(self, degrees, pivot):
        return None


class SpatialRuntimeV2Contracts(unittest.TestCase):
    def test_scene_round_trip_is_lossless_for_builtin_nodes(self):
        scene = Scene(500, 400, id="roundtrip")
        scene.styles.register("fill", "accent", fill="#ff3366")
        parent_frame = Frame(Point(250, 200), 400, 300)
        scene.add(
            Circle(
                (40, 40),
                12,
                id="circle",
                frame=Frame(Point(40, 40), 24, 24, parent=parent_frame),
            )
        )
        scene.add(Ellipse((80, 40), 15, 8, id="ellipse"))
        scene.add(Rect(110, 25, 30, 25, id="rect", radius=3))
        scene.add(Line((20, 90), (90, 90), id="line"))
        path = (
            Path((20, 120), id="path")
            .line_to((60, 120))
            .quadratic_to((80, 100), (100, 120))
        )
        scene.add(path)
        scene.add(Polyline([(20, 150), (40, 160), (70, 145)], id="polyline"))
        polygon = scene.add(Polygon([(120, 120), (160, 120), (150, 160)], id="polygon"))
        scene.add(
            CompoundRegion(
                [
                    ([(180, 120), (230, 120), (230, 170), (180, 170)], True),
                    ([(195, 135), (215, 135), (215, 155), (195, 155)], False),
                ],
                id="compound",
            )
        )
        scene.add(Text("Spatial", (20, 210), id="text", font_size=18))
        layer_group = LayerGroup(id="layers")
        layer_group.add(Circle((270, 50), 9, id="child"))
        scene.add(layer_group)

        skeleton = Skeleton("skeleton")
        skeleton.joint("root", (270, 120), fixed=True)
        skeleton.connect("root", "tip", length=40, angle=20)
        scene.add(skeleton)

        surface = Surface(
            top=[(320, 100), (380, 100)],
            left=[(320, 100), (320, 160)],
            right=[(380, 100), (380, 160)],
            bottom=[(320, 160), (380, 160)],
            id="surface",
            samples=8,
        )
        scene.add(surface)
        scene.add(Ribbon([(20, 260), (100, 250)], 12, id="ribbon"))
        scene.add(Tube([(120, 260), (200, 250)], 10, id="tube"))
        scene.add(Envelope.around([polygon], id="envelope", padding=3))
        scene.add(Hull.around([polygon], id="hull"))
        scene.add(StrokeRegion([(230, 260), (300, 250)], 8, id="stroke"))
        bundle_spine = Polyline([(330, 240), (400, 260)], id="bundle_spine")
        scene.add(
            Bundle(
                bundle_spine,
                count=3,
                spread=8,
                jitter=0.1,
                seed="stable",
                id="bundle",
            )
        )
        scene.add(DemoComponent(id="component"))
        scene.anchor = "unrelated runtime attribute"
        scene.relate("attached", "circle", ("rect", "ellipse"), at="center")
        scene.constrain("circle", horizontally_aligned_with="rect")
        scene.constrain("ellipse", vertically_aligned_with="rect")
        scene.constrain("path", distance_from="line", value=25)
        scene.constrain("polygon", offset_from="rect", offset=(10, 20))
        scene.constrain("circle", inside="layers", padding=0)
        scene.constrain(
            "ellipse", minimum_gap_from="circle", gap=4, axis="x", direction=1
        )
        scene.constrain("line", parallel_to="path")
        scene.snapshot("not-persisted")

        with tempfile.TemporaryDirectory() as directory:
            target = FilePath(directory) / "scene.json"
            scene.save(target)
            restored = Scene.load(target)

        self.assertEqual(scene_to_dict(scene), scene_to_dict(restored))
        self.assertEqual(restored._snapshots, {})
        self.assertIsInstance(restored["component"], FrozenComponent)
        self.assertIn("DemoComponent", restored["component"].component_class)
        self.assertEqual(restored.styles.presets["fill"]["accent"]["fill"], "#ff3366")
        self.assertIsNotNone(restored["circle"].frame.parent)

    def test_unknown_nodes_and_legacy_scenes_fail_explicitly(self):
        scene = Scene(10, 10)
        scene.add(UnsupportedNode(id="unsupported"))
        with self.assertRaises(SceneEncodeError):
            scene.to_dict()
        with tempfile.TemporaryDirectory() as directory:
            target = FilePath(directory) / "legacy.json"
            target.write_text(json.dumps({"width": 10, "height": 10}), encoding="utf-8")
            with self.assertRaisesRegex(SceneSchemaError, "regenerate"):
                Scene.load(target)

    def test_malformed_scene_envelopes_fail_explicitly(self):
        malformed = [
            [],
            {"schema": "other", "schema_version": 1},
            {"schema": "spatial.scene", "schema_version": 99},
            {"schema": "spatial.scene", "schema_version": 1},
        ]
        for document in malformed:
            with self.subTest(document=document):
                with self.assertRaises(SceneSchemaError):
                    scene_from_dict(document)

        with tempfile.TemporaryDirectory() as directory:
            missing = FilePath(directory) / "missing.json"
            with self.assertRaises(SceneSchemaError):
                load_scene(missing)
            invalid = FilePath(directory) / "invalid.json"
            invalid.write_text("{", encoding="utf-8")
            with self.assertRaises(SceneSchemaError):
                load_scene(invalid)

    def test_nonconvergent_and_invalid_edits_roll_back(self):
        scene = Scene(200, 100)
        scene.add(Circle((20, 50), 5, id="a"))
        scene.add(Circle((80, 50), 5, id="b"))
        scene.add(Circle((140, 50), 5, id="c"))
        scene.constrain("a", horizontally_aligned_with="b")
        scene.constrain("a", horizontally_aligned_with="c")
        original = scene["a"].center
        with self.assertRaises(EditRejectedError) as rejected:
            with scene.edit("conflict"):
                scene["a"].move(dx=1)
        self.assertFalse(rejected.exception.result.committed)
        self.assertEqual(scene["a"].center, original)
        self.assertFalse(scene.undo())

        with scene.edit("allow conflict", allow_invalid=True) as edit:
            scene["a"].move(dx=1)
        self.assertTrue(edit.result.committed)
        self.assertFalse(edit.result.solve_report.converged)
        self.assertTrue(scene.undo())

        clean = Scene(100, 100)
        clean.add(Circle((20, 20), 5, id="dot"))
        with self.assertRaises(EditRejectedError):
            with clean.edit("dangling dependency"):
                clean["dot"].dependencies.add("missing")
        self.assertNotIn("missing", clean["dot"].dependencies)

    def test_patch_operations_are_atomic_and_dry_runs_do_not_mutate(self):
        scene = Scene(200, 120)
        scene.group("left")
        scene.group("right")
        scene.add(Circle((20, 20), 5, id="dot"), parent="left")
        original = scene["left.dot"].center
        preview = scene.apply_patch(
            {
                "schema": "spatial.patch",
                "schema_version": 1,
                "label": "preview",
                "operations": [
                    {"op": "move", "target": "left.dot", "dx": 10, "dy": 5},
                    {
                        "op": "set_style",
                        "target": "left.dot",
                        "style": {"fill": "#ff0000"},
                    },
                ],
            },
            dry_run=True,
        )
        self.assertTrue(preview.dry_run)
        self.assertFalse(preview.applied)
        self.assertEqual(scene["left.dot"].center, original)

        result = scene.apply_patch(
            {
                "schema": "spatial.patch",
                "schema_version": 1,
                "label": "edit",
                "operations": [
                    {"op": "move", "target": "left.dot", "dx": 10, "dy": 5},
                    {
                        "op": "set_metadata",
                        "target": "left.dot",
                        "metadata": {"purpose": "test"},
                    },
                    {
                        "op": "set_anchor",
                        "target": "left.dot",
                        "name": "focus",
                        "point": [30, 25],
                    },
                    {"op": "set_z", "target": "left.dot", "z": 9},
                    {"op": "set_role", "target": "left.dot", "role": "detail"},
                    {"op": "set_visibility", "target": "left.dot", "visible": True},
                    {"op": "reparent", "target": "left.dot", "parent": "right"},
                ],
            }
        )
        self.assertTrue(result.applied)
        self.assertIn("right.dot", scene)
        self.assertEqual(scene["right.dot"].metadata["purpose"], "test")
        self.assertEqual(scene["right.dot"].role, "detail")

        with self.assertRaises(PatchSchemaError):
            scene.apply_patch(
                {
                    "schema": "spatial.patch",
                    "schema_version": 1,
                    "label": "atomic failure",
                    "operations": [
                        {"op": "move", "target": "right.dot", "dx": 100, "dy": 0},
                        {"op": "unknown", "target": "right.dot"},
                    ],
                }
            )
        self.assertEqual(scene["right.dot"].center.x, original.x + 10)

    def test_renderer_and_inspection_documents_are_versioned(self):
        scene = Scene(30, 30)
        scene.add(Circle((15, 15), 5, id="dot"))
        canvas = scene.render_canvas()
        inspection = scene.inspect(detail="full", structured=True)
        self.assertEqual(canvas["schema"], "spatial.canvas")
        self.assertEqual(inspection["schema"], "spatial.inspection")
        self.assertIn("handles", inspection["nodes"][0])

    def test_remaining_patch_operations(self):
        scene = Scene(240, 160)
        scene.group("shapes")
        scene.add(Circle((180, 80), 8, id="target"))

        added = scene.apply_patch(
            {
                "schema": "spatial.patch",
                "schema_version": 1,
                "label": "add and transform",
                "operations": [
                    {
                        "op": "add_node",
                        "parent": "shapes",
                        "node": node_to_dict(Rect(20, 30, 20, 10, id="box")),
                    },
                    {
                        "op": "move_to",
                        "target": "shapes.box",
                        "point": [60, 60],
                    },
                    {
                        "op": "scale",
                        "target": "shapes.box",
                        "sx": 2,
                        "sy": 1.5,
                    },
                    {
                        "op": "rotate",
                        "target": "shapes.box",
                        "degrees": 30,
                    },
                    {
                        "op": "edit_handles",
                        "target": "shapes.box",
                        "handles": {"width": 50, "corner_radius": 4},
                    },
                    {
                        "op": "add_relation",
                        "relation": {
                            "kind": "tracks",
                            "source": "shapes.box",
                            "target": "target",
                            "parameters": {"at": "center"},
                        },
                    },
                    {
                        "op": "add_constraint",
                        "constraint": {
                            "type": "minimum_gap",
                            "source": "target",
                            "target": "shapes.box",
                            "axis": "x",
                            "gap": 2,
                            "direction": 1,
                        },
                    },
                ],
            }
        )
        self.assertTrue(added.applied)
        box = scene["shapes.box"]
        self.assertEqual(box.width, 50)
        self.assertEqual(box.radius, 4)
        self.assertEqual(box.rotation, 30)
        self.assertIn("target", box.dependencies)
        self.assertEqual(len(scene.relations), 1)
        self.assertEqual(len(scene.constraints.constraints), 1)

        removed_links = scene.apply_patch(
            {
                "schema": "spatial.patch",
                "schema_version": 1,
                "label": "remove links",
                "operations": [
                    {"op": "remove_relation", "index": 0},
                    {"op": "remove_constraint", "index": 0},
                ],
            }
        )
        self.assertTrue(removed_links.applied)
        self.assertNotIn("target", scene["shapes.box"].dependencies)
        self.assertEqual(scene.relations, [])
        self.assertEqual(scene.constraints.constraints, [])

        removed_node = scene.apply_patch(
            {
                "schema": "spatial.patch",
                "schema_version": 1,
                "label": "remove node",
                "operations": [{"op": "remove_node", "target": "shapes.box"}],
            }
        )
        self.assertTrue(removed_node.applied)
        self.assertNotIn("shapes.box", scene)


if __name__ == "__main__":
    unittest.main()
