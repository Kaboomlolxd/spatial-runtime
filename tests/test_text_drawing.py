import subprocess
import sys
import tempfile
import unittest
from itertools import pairwise
from pathlib import Path
from random import Random

from spatial import scanlines as scan
from spatial.drawing import apply_edits, exact_changes, parse

DRAWING = """canvas 9 6
# A world note
layer outline
mark edge 1 1 # Near corner
y[1,2) x[1,7) # Top
y[2,4) x[1,2) x[6,7)
y[4,5) x[1,7)
layer detail
mark dot 4 2
y[2,3) x[4,5)
"""


def pixels(mask):
    return {
        (x, y)
        for band in mask
        for y in range(band.top, band.bottom)
        for start, end in band.ink
        for x in range(start, end)
    }


def pixel_mask(points):
    return scan.rectangles((x, y, x + 1, y + 1) for x, y in points)


class TextDrawingTests(unittest.TestCase):
    def test_round_trip_marks_notes_and_cross_layer_views(self):
        drawing = parse(DRAWING)
        self.assertEqual(parse(drawing.to_text()), drawing)
        self.assertIn("3 px right, 1 px down", drawing.compare("outline:edge", "dot"))
        self.assertIn("# y[1,2) Top", drawing.read(drawing.canvas, layer="outline", vertical=False, stack=False))
        stack = drawing.read((4, 0, 5, 6), layer=None, vertical=True, stack=True)
        self.assertIn("y[1,2)=outline  y[2,3)=detail  y[3,4)=.", stack)
        self.assertIn("y[0,1)=.", stack)
        self.assertIn("y[5,6)=.", stack)

    def test_hidden_edit_and_atomic_rejection(self):
        drawing = parse(DRAWING)
        edited, summary = apply_edits(drawing, "add outline y[2,3) x[4,5)")
        self.assertIn("1 added under other ink", summary)
        self.assertIn("composite +0 -0 px", summary)
        self.assertEqual(drawing.render(2).pixels, edited.render(2).pixels)
        self.assertIn("x[4,5)=detail>outline", edited.read((3, 2, 6, 3), layer="outline", vertical=False, stack=True))
        with self.assertRaisesRegex(ValueError, "Edit line 2"):
            apply_edits(drawing, "erase outline y[1,2) x[1,7)\nmove detail 10 0")
        self.assertEqual(drawing, parse(DRAWING))
        with self.assertRaisesRegex(ValueError, "bands .* overlap"):
            parse(DRAWING + "y[2,4) x[4,5)\n")

    def test_mask_operations_and_contour_edges_match_pixel_reference(self):
        random = Random(53)
        domain = [(x, y) for x in range(8) for y in range(6)]
        for _ in range(120):
            first, second = ({p for p in domain if random.randrange(3)} for _ in range(2))
            a, b = (scan.rectangles((x, y, x + 1, y + 1) for x, y in points) for points in (first, second))
            self.assertEqual(pixels(scan.coverage((a, b))), first | second)
            self.assertEqual(pixels(scan.subtract(a, b)), first - second)
            self.assertEqual(pixels(scan.transpose(a)), {(y, x) for x, y in first})
            expected = set()
            for x, y in first:
                corners = [(x, y), (x + 1, y), (x + 1, y + 1), (x, y + 1), (x, y)]
                neighbors = [(x, y - 1), (x + 1, y), (x, y + 1), (x - 1, y)]
                expected.update(edge for edge, neighbor in zip(pairwise(corners), neighbors, strict=True) if neighbor not in first)
            actual = set()
            for path in scan.contours(a):
                for (x, y), (end_x, end_y) in pairwise(path):
                    dx = (end_x > x) - (end_x < x)
                    dy = (end_y > y) - (end_y < y)
                    while (x, y) != (end_x, end_y):
                        actual.add(((x, y), (x + dx, y + dy)))
                        x, y = x + dx, y + dy
            self.assertEqual(actual, expected)

    def test_proximity_matches_small_pixel_masks(self):
        random = Random(61)
        domain = [(x, y) for x in range(7) for y in range(5)]
        kinds = {
            (0, 0): scan.ProximityKind.OVERLAP,
            (0, 1): scan.ProximityKind.EDGE,
            (1, 1): scan.ProximityKind.CORNER,
            (0, 2): scan.ProximityKind.GAP,
        }
        seen = set()
        for _ in range(250):
            first, second = (random.sample(domain, random.randrange(7)) for _ in range(2))
            masks = [scan.rectangles((x, y, x + 1, y + 1) for x, y in points) for points in (first, second)]
            expected = {kind: set() for kind in kinds.values()}
            for x, y in first:
                for u, v in second:
                    dx, dy = abs(x - u), abs(y - v)
                    if (kind := kinds.get((min(dx, dy), max(dx, dy)))) is not None:
                        expected[kind].add(((x, y), (u, v)))
            actual = scan.proximity(*masks)
            kind = next((kind for kind, pairs in expected.items() if pairs), None)
            seen.add(kind)
            if kind is None:
                self.assertIsNone(actual)
                continue
            self.assertIsNotNone(actual)
            self.assertEqual(actual.kind, kind)
            self.assertEqual(actual.count, len(expected[kind]))
            x0, y0, x1, y1 = actual.example
            dx, dy = actual.offset
            for x in range(x0, x1):
                for y in range(y0, y1):
                    self.assertIn(((x, y), (x + dx, y + dy)), expected[kind])
        self.assertEqual(seen, {None, *kinds.values()})

    def test_overview_limits_pairs_and_can_focus(self):
        drawing = parse("canvas 1 1\n" + "".join(
            f"layer part-{i}\ny[0,1) x[0,1)\n" for i in range(6)
        ))
        self.assertEqual(drawing.overview().count("overlapping px"), 8)
        self.assertIn("+7 more pairs", drawing.overview())
        focused = drawing.overview(layer="part-5")
        self.assertEqual(focused.count("part-5 / part-"), 5)
        self.assertNotIn("layer part-4", focused)

    def test_move_annotations_with_whole_layer(self):
        drawing = parse(DRAWING)
        patch = "move outline 1 1"
        ink_only, _ = apply_edits(drawing, patch)
        edited, summary = apply_edits(drawing, patch + " with-annotations")
        self.assertEqual(ink_only.mask("outline"), edited.mask("outline"))
        self.assertEqual(ink_only.layer("outline").notes, [((1, 2), "Top")])
        self.assertEqual(edited.layer("outline").notes, [((2, 3), "Top")])
        self.assertIn("outline moved 1 row note", summary)
        self.assertEqual(edited.find_mark("edge").note, "Near corner")
        self.assertIn("outline:edge -> (2,2)", summary)
        self.assertEqual(parse(edited.to_text()), edited)
        self.assertEqual(drawing, parse(DRAWING))

        # A landmark in empty canvas space still has to fit after the move.
        with_guide = parse(DRAWING.replace("mark edge", "mark guide 8 0\nmark edge"))
        with self.assertRaisesRegex(ValueError, "Edit line 2"):
            apply_edits(with_guide, "mark detail dot 5 2\nmove outline 1 0 with-annotations")
        self.assertEqual(with_guide.find_mark("dot").x, 4)
        self.assertEqual(with_guide.find_mark("guide").x, 8)

    def test_white_is_opaque_and_an_erase_reveals_retained_ink(self):
        drawing = parse("""canvas 6 3
layer lower
y[1,2) x[0,2)
layer upper
y[1,2) x[3,4)
white y[1,2) x[1,3) # Paper
""")
        self.assertEqual(parse(drawing.to_text()), drawing)
        self.assertEqual(pixels(drawing.mask()), {(0, 1), (3, 1)})
        stack = drawing.read((0, 1, 6, 2), layer=None, vertical=False, stack=True)
        self.assertIn("x[1,2)=upper:white>lower", stack)
        self.assertIn("x[2,3)=upper:white  x[3,4)=upper  x[4,6)=.", stack)
        self.assertIn("x[1,3)=white", drawing.read(drawing.canvas, layer="upper", vertical=False, stack=False))
        after, summary = apply_edits(drawing, "erase upper y[1,2) x[1,3)\nwhite upper y[1,2) x[0,1)")
        self.assertEqual(pixels(after.mask()), {(1, 1), (3, 1)})
        self.assertIn("lower | 1 ink px revealed | x[1,2) y[1,2)", summary)
        self.assertIn("lower | 1 ink px covered | x[0,1) y[1,2)", summary)
        self.assertEqual(list(exact_changes(drawing, after, (1, 1, 2, 2))), [
            "lower visible black + y[1,2)  x[1,2)",
            "upper white - y[1,2)  x[1,2)",
        ])
        with self.assertRaisesRegex(ValueError, "Black and white paint overlap"):
            parse(drawing.to_text().replace("white y[1,2)  x[1,3)", "white y[1,2)  x[1,4)"))

    def test_move_and_paint_overwrite_old_paint_on_the_same_layer(self):
        drawing = parse("""canvas 7 3
layer mixed
y[1,2) x[1,2) x[4,5)
white y[1,2) x[2,3) x[3,4)
""")
        after, _ = apply_edits(drawing, "move mixed 2 0 x[1,3) y[1,2)")
        self.assertEqual(pixels(after.layer("mixed").ink), {(3, 1)})
        self.assertEqual(pixels(after.layer("mixed").white), {(4, 1)})
        after, _ = apply_edits(after, "add mixed y[1,2) x[4,5)\nwhite mixed y[1,2) x[3,4)")
        self.assertEqual(pixels(after.layer("mixed").ink), {(4, 1)})
        self.assertEqual(pixels(after.layer("mixed").white), {(3, 1)})

    def test_visible_ink_matches_topmost_pixel_reference(self):
        random = Random(82)
        domain = [(x, y) for x in range(6) for y in range(5)]
        for _ in range(40):
            drawing = parse("canvas 6 5\nlayer low\nlayer mid\nlayer high\n")
            top = {}
            for name, layer in drawing.layers.items():
                colors = {p: random.randrange(3) for p in domain}
                layer.ink = pixel_mask(p for p in domain if colors[p] == 1)
                layer.white = pixel_mask(p for p in domain if colors[p] == 2)
                top.update((p, (name, c)) for p, c in colors.items() if c)
            self.assertEqual(
                {name: pixels(mask) for name, mask in drawing.visible_ink().items()},
                {name: {p for p, color in top.items() if color == (name, 1)} for name in drawing.layers},
            )
            expected = bytes(0 if top.get(p, ("", 0))[1] == 1 else 255
                             for p in sorted(domain, key=lambda p: (p[1], p[0])))
            self.assertEqual(drawing.render(1).pixels[::4], expected)

    def test_contact_sites_match_pixel_pair_footprints(self):
        random = Random(109)
        domain = [(x, y) for x in range(9) for y in range(7)]
        kinds = {
            (0, 0): scan.ProximityKind.OVERLAP,
            (0, 1): scan.ProximityKind.EDGE,
            (1, 1): scan.ProximityKind.CORNER,
            (0, 2): scan.ProximityKind.GAP,
        }
        for _ in range(50):
            first, second = (set(random.sample(domain, 16)) for _ in range(2))
            witnesses = {kind: [] for kind in kinds.values()}
            for a in first:
                for b in second:
                    distances = tuple(sorted(abs(x - y) for x, y in zip(a, b, strict=True)))
                    kind = kinds.get(distances)
                    if kind is None or (a != b and (a in second or b in first)):
                        continue
                    footprint = {a, b}
                    if kind == scan.ProximityKind.GAP:
                        middle = ((a[0] + b[0]) // 2, (a[1] + b[1]) // 2)
                        if middle in first or middle in second:
                            continue
                        footprint.add(middle)
                    witnesses[kind].append(footprint)
            a_mask, b_mask = pixel_mask(first), pixel_mask(second)
            for kind, footprints in witnesses.items():
                expected = []
                pending = set().union(*footprints)
                while pending:
                    queue = [pending.pop()]
                    group = set(queue)
                    for x, y in queue:
                        neighbors = {(u, v) for u in range(x - 1, x + 2) for v in range(y - 1, y + 2)}
                        queue.extend(neighbors & pending)
                        group.update(neighbors & pending)
                        pending.difference_update(neighbors)
                    xs, ys = zip(*group, strict=True)
                    box = (min(xs), min(ys), max(xs) + 1, max(ys) + 1)
                    expected.append((sum(footprint <= group for footprint in footprints), box))
                self.assertEqual(sorted(scan.contact_sites(a_mask, b_mask, kind)), sorted(expected))
                self.assertEqual(sorted(scan.contact_sites(b_mask, a_mask, kind)), sorted(expected))

    def test_bend_keeps_anchors_and_rejects_changes_to_other_contours(self):
        source = "canvas 14 10\nlayer tail\ny[2,8) x[2,8)\n"
        drawing = parse(source)
        patch = "bend tail black 1 1 2 x[7,13) y[2,8) via 11 5"
        after, _ = apply_edits(drawing, patch)
        self.assertEqual(pixels(after.mask()) - pixels(drawing.mask()), {(8, y) for y in range(3, 7)})
        self.assertFalse(pixels(drawing.mask()) - pixels(after.mask()))
        path, = scan.contours(after.mask())
        self.assertIn((8, 2), path)
        self.assertIn((8, 8), path)
        after, _ = apply_edits(drawing, "bend tail black 1 3 0 x[0,2) y[2,8) via 0 5")
        self.assertEqual(pixels(after.mask()) - pixels(drawing.mask()), {(1, y) for y in range(3, 7)})
        with self.assertRaisesRegex(ValueError, "must fit inside"):
            apply_edits(drawing, patch.replace("x[7,13)", "x[7,10)"))
        with self.assertRaisesRegex(ValueError, "must progress"):
            apply_edits(drawing, patch.replace("11 5", "11 8 11 2"))
        neighbor = parse(source.replace("x[2,8)", "x[2,8) x[9,10)"))
        with self.assertRaisesRegex(ValueError, "Edit line 2: New curve would change an unselected edge"):
            apply_edits(neighbor, "white tail y[0,1) x[0,1)\n" + patch)
        self.assertFalse(neighbor.layer("tail").white)

    def test_paint_bend_keeps_interior_ink_and_adds_white_with_an_inner_edge(self):
        drawing = parse("""canvas 20 14
layer tail
y[3,11) x[3,4) x[9,10)
white y[3,11) x[4,9)
""")
        patch = "bend tail paint 1 1 2 x[9,18) y[3,11) via 17 7"
        plain, _ = apply_edits(drawing, patch)
        stroked, _ = apply_edits(drawing, patch + " stroke 1")
        old, new = drawing.layer("tail"), stroked.layer("tail")
        self.assertEqual(new.paint(), plain.layer("tail").paint())
        self.assertTrue(pixels(old.ink) < pixels(new.ink))
        self.assertIn((10, 6), pixels(new.white))
        self.assertIn((12, 6), pixels(new.ink))
        self.assertFalse(scan.intersection(new.ink, new.white))
        self.assertEqual(parse(stroked.to_text()), stroked)

    def test_cli_preview_save_and_render(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, saved, png = (root / name for name in ("in.spans", "out.spans", "out.png"))
            source.write_text(DRAWING, encoding="utf-8")

            def draw(path, *args, patch=None):
                return subprocess.run(
                    [sys.executable, "-m", "spatial", "draw", str(path), *args],
                    input=patch, capture_output=True, text=True, check=False,
                )

            route = draw(source, "compare", "edge", "dot", "outline:edge")
            self.assertEqual(route.returncode, 0, route.stderr)
            self.assertEqual(route.stdout.splitlines(), [
                "edge (1,1) -> dot (4,2) | 3 px right, 1 px down",
                "dot (4,2) -> outline:edge (1,1) | 3 px left, 1 px up",
                "edge -> outline:edge overall | same x, same y",
            ])
            invalid_route = draw(source, "compare", "edge", "dot", "missing")
            self.assertEqual(invalid_route.returncode, 2)
            self.assertEqual(invalid_route.stdout, "")
            self.assertIn("Unknown mark: missing", invalid_route.stderr)

            patch = "move detail 0 1 x[4,5) y[2,3)\nmark detail dot 4 3"
            overview = draw(source, "overview", "--layer", "detail")
            self.assertEqual(overview.returncode, 0, overview.stderr)
            self.assertIn("detail / outline | 1 shared edge, along x[4,5) at y=2", overview.stdout)
            preview = draw(source, "edit", "-", patch=patch)
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertIn("detail:dot -> (4,3)", preview.stdout)
            self.assertIn("x[4,5) at y=2 -> 1 shared edge, along x[4,5) at y=4", preview.stdout)
            self.assertEqual(source.read_text(encoding="utf-8"), DRAWING)
            rejected = draw(source, "edit", "-", "--write", str(saved), patch=patch + "\nmove detail 9 0")
            self.assertEqual(rejected.returncode, 2)
            self.assertFalse(saved.exists())
            applied = draw(source, "edit", "-", "--write", str(saved), patch=patch)
            self.assertEqual(applied.returncode, 0, applied.stderr)
            self.assertEqual(pixels(parse(saved.read_text(encoding="utf-8")).mask("detail")), {(4, 3)})
            rendered = draw(saved, "render", str(png), "--scale", "2")
            self.assertEqual(rendered.returncode, 0, rendered.stderr)
            self.assertEqual(png.read_bytes()[16:24], b"\0\0\0\x12\0\0\0\x0c")

    def test_cli_contacts_pages_and_bend_workflow(self):
        source_text = """canvas 40 14
layer lower
y[6,7) x[8,9) x[10,11)
layer tail
white y[2,10) x[2,9)
layer first
y[12,13) x[0,1) x[4,5) x[8,9) x[12,13) x[16,17) x[20,21) x[24,25) x[28,29) x[32,33)
layer second
y[12,13) x[0,1) x[4,5) x[8,9) x[12,13) x[16,17) x[20,21) x[24,25) x[28,29) x[32,33)
"""
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "in.spans"
            saved = Path(directory) / "out.spans"
            source.write_text(source_text, encoding="utf-8")

            def draw(path, *args, patch=None):
                result = subprocess.run(
                    [sys.executable, "-m", "spatial", "draw", str(path), *args],
                    input=patch, capture_output=True, text=True, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout

            self.assertIn("9 sites", draw(source, "contacts", "first", "second"))
            self.assertIn("+1 more site | --page 2", draw(source, "contacts", "first", "second"))
            self.assertIn("9 | 1 overlapping px | read --stack --box 32 12 33 13",
                          draw(source, "contacts", "first", "second", "--page", "2"))
            self.assertIn("0 sites", draw(source, "contacts", "lower", "tail"))
            self.assertIn("1 | 1 overlapping px | read --stack --box 8 6 9 7",
                          draw(source, "contacts", "lower", "tail", "--paint"))
            self.assertIn("0 sites", draw(source, "contacts", "lower", "tail", "--visible"))
            self.assertIn("x[8,9)=tail:white>lower",
                          draw(source, "read", "--stack", "--box", "8", "6", "9", "7"))
            self.assertIn("1 outer | x[2,9) y[2,10) | 4 corners",
                          draw(source, "trace", "--layer", "tail", "--white", "--list"))
            self.assertIn("2 hole | x[2,9) y[2,10) | 4 corners",
                          draw(source, "trace", "--layer", "tail", "--empty", "--list"))
            trace = ("trace", "--layer", "tail", "--paint", "--index", "1", "--within")
            self.assertIn("1 (9,2) -> 2 (9,10) | 1 edge", draw(source, *trace, "8", "2", "10", "10"))
            self.assertIn("3 (2,10) -> 0 (2,2) | 1 edge", draw(source, *trace, "0", "0", "2", "10"))
            self.assertIn("Full outline | 4 edges", draw(source, *trace, "0", "0", "40", "14"))
            patch = "bend tail paint 1 1 2 x[5,10) y[2,10) via 5 6 stroke 1"
            preview = draw(source, "edit", "-", "--changes", "--box", "8", "6", "9", "7", patch=patch)
            self.assertIn("lower visible black + y[6,7)  x[8,9)", preview)
            self.assertIn("tail white - y[6,7)  x[8,9)", preview)
            self.assertEqual(source.read_text(encoding="utf-8"), source_text)
            draw(source, "edit", "-", "--write", str(saved), patch=patch)
            self.assertNotIn("bend", saved.read_text(encoding="utf-8"))
            self.assertIn("x[8,9)=lower", draw(saved, "read", "--stack", "--box", "8", "6", "9", "7"))
