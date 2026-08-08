# Spatial Runtime API selection

## Scene and identity

```python
scene = Scene(width, height, id="drawing")
scene.group("hero", frame=Frame(Point(300, 250), 240, 360))
scene.add(node, parent="hero")
scene.group("head", parent="hero")  # nesting is always explicit
scene["hero.head"]
scene.remove("hero.old_detail")
```

Use `Group` for hierarchy and `Component` plus `@layer` for reusable,
dependency-ordered generation. Use `LayerGroup` for functional layer folders.
Use `@structural` and `@detail` to assign generated roles.

## Primitives and paths

Available nodes: `Circle`, `Ellipse`, `Rect`, `Line`, `Path`, `Polyline`,
`Polygon`, `CompoundRegion`, and `Text`.

Paths support `line_to`, `quadratic_to`, `cubic_to`, `curve_by`, `close`,
`point_at`, `tangent_at`, `normal_at`, `curvature_at`, `offset`, `expand`, and
`bundle`.

## Spatial semantics

```python
node.anchor("tip", point)
scene.place("label").above("subject", gap=12)
scene.relate("attached", "arm", "torso", at="shoulder")
scene.constrain("left_eye", vertically_aligned_with="right_eye")
scene.solve_constraints()
```

Constraints cover alignment, distance, offset, inside containment, minimum gap,
parallelism, and perpendicularity. Topology predicates include `inside`,
`outside`, `touching`, `above`, `below`, `left_of`, `right_of`, `centered_on`,
`aligned_with`, `parallel`, `perpendicular`, and `between`.

## Derived geometry and deformation

- `Ribbon`, `Tube`, `Envelope`, `Hull`, `StrokeRegion`
- `union`, `subtract`, `intersect`, `xor` or node operators `|`, `-`, `&`, `^`
- `Stretch`, `Squash`, `Bend`, `Warp`, `Taper`, `Noise`, `Smooth`
- `node.cage()` and `node.handles()` for semantic editing
- `Skeleton` for joints, bones, chains, posing, and tubes around rigs

Boolean subtraction and XOR produce compound contours. Intersection uses convex
polygon clipping. These are deterministic illustration operations, not a
general CAD polygon kernel.

## Fields and procedural construction

Fields: `DirectionField`, `GravityField`, `RadialField`, `CurlField`,
`AttractorField`, `RepulsionField`, `NoiseField`, and `CompositeField`. Use
`field.sample(point)` or `field.trace(...)`.

Generators: `repeat_along`, `scatter_inside`, `grid_inside`, `radial_repeat`,
`follow_contour`, `alternate`, `cluster`, and `Bundle`. Always supply stable
seeds to randomized generation. Use `variation(seed)` for controlled parameter
jitter.

Use `Grammar` for recursive branching, `Pattern` for tiled rows,
`Perspective.one_point` or `.two_point` for projected boxes and lines, and
`Surface.from_boundaries` for Coons-style sampling, flow, normals, and grids.

## Styling, roles, and validation

```python
node.semantic_style(fill="paper", outline="bold")
node.role = "structural"  # or "detail", "guide"
node.set_lod(summary="compact description")
node.set_occlusion(may_cover=["shadow"], must_not_cover=["eyes"])
node.metadata["collision"] = True
```

Register project-specific semantic styles with `scene.styles.register`.
Validation checks canvas bounds, required/protected coverage, and collision
metadata.

Use numeric `z` values for stacking; all drawable nodes are globally sorted by
`(z, full_id)`. A group's `z` does not offset its descendants. For opacity that
matches SVG and PNG, use `opacity`, `fill_opacity`, and `stroke_opacity`;
the latter two affect only their respective paint channel.

## Inspection, history, and rendering

```python
scene.find(tag="eye", inside="hero.head")
scene.query("dark detail inside hero")
scene.inspect(detail="full", structured=True)
scene.occupancy(resolution=(12, 12))
scene.validate()
scene.snapshot("before")
with scene.edit("targeted change") as edit:
    edit["node"].move(dx=2)
scene.snapshot("after")
scene.diff("before", "after")
scene.visual_diff("before", "after")
scene.undo()
scene.redo()
```

Outputs: `render_svg`, `render_blueprint`, `render_raster`, `render_pdf`,
`render_canvas`, `save`, and `Scene.load`. Use `scene.view(targets)` for scoped
inspection and cropped SVG rendering.
