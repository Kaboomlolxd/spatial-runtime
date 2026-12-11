# Drawing experience audit

The runtime can preserve scene structure and render valid 2D vectors. It does
not yet give an LLM enough visual direction to reliably make an appealing
image. `Scene.validate()` checks mechanical correctness such as canvas bounds,
references, and declared occlusions. It cannot decide whether a face reads
well, a pose is expressive, or detail supports the subject.

## Findings from the current examples

- `examples/complete_scene.py` is an API demonstration. Its figure, cloth,
  tree, orbit, particles, and box share a canvas without a clear visual story.
  It is useful for exercising features, not as a visual quality target.
- The previous `examples/portrait.py` output hid its eyes behind the skull and
  placed a large hair shape over the face. `Component.materialize()` assigned
  layer depth only to direct children. Descendants of layer groups kept zero
  depth, so the renderer fell back to lexical ID order. The layer propagation
  fix and a negative depth for back hair restore the intended order.
- The raster renderer in `raster.py` uses simple polygon scan conversion and
  line drawing. It has no antialiasing, and its text is a rectangle placeholder.
  PNG output can therefore look rougher than the SVG. This also makes pixel
  differences a weak proxy for perceived drawing quality.
- There is no model orchestration code in this repository. The drawing skill
  describes a render and inspect loop, but the runtime cannot make a model
  observe the image or apply a visual correction. Better geometry APIs alone
  will not close that loop.

## Improvements made in this pass

- Component layer depth now reaches nested generated shapes. Explicit nonzero
  depth on a shape still takes precedence.
- `Scene.composition()` reports foreground and tagged focal bounds, canvas
  ratios, margins, fill palette, line widths, and framing hints. A large filled
  rectangle is treated as background. Hints are advisory and do not reject an
  edit.
- `spatial cycle` includes the composition report in `feedback.json`. Studio
  shows it and offers thirds and focal bounds as an optional canvas overlay.
- The drawing skill now asks authors to tag the main subject `focal`, measure
  it before adding detail, and inspect the composition report during the loop.

## Recommended next work

1. **Give the LLM a visual target.** Let a task specify an intended style,
   focal subject, reference image when available, palette, and output size.
   Require a thumbnail review before detail. A generic scene grammar is not
   enough to infer all those choices from a short prompt.
2. **Add reusable subject components.** A small set of well-designed faces,
   bodies, diagrams, charts, and layout patterns would let the model choose and
   customize proven shapes instead of inventing dozens of coordinates. Keep
   them as editable semantic components.
3. **Make visual feedback actionable.** Add optional checks for subject scale,
   edge clearance, accidental tangencies, background contrast, and line-width
   consistency. Keep heuristics advisory, since deliberate styles can violate
   them. Show the model crops of the problem area alongside the node IDs.
4. **Improve raster output.** Add an optional high-quality SVG-to-PNG path or
   supersampled rasterization. Preserve the current deterministic renderer for
   pixel diffs and tests until a replacement is validated.
5. **Support reference-driven iteration.** Store a brief and optional reference
   alongside a scene session. Compare the rendered result to that brief after
   each cycle, then propose a small patch with a clear before/after visual.

## Where Three.js fits

Three.js is useful if the product should create and edit actual 3D scenes:
meshes, cameras, lights, materials, and orbit controls. It can also import SVG
paths and turn them into flat or extruded meshes. That is an opt-in 3D output
path from the existing 2D scene, not a fix for weak 2D composition. A model
that places the eyes behind the skull will make the same mistake in a WebGL
renderer.

If 3D becomes a goal, keep `spatial.scene` as the semantic source and build a
separate adapter. Start with supported shapes and explicit depth/camera
metadata, then map stable IDs into Three.js objects for selection. Define how
text, strokes, fills, occlusion, and SVG-specific styles translate before
promising parity. Keep SVG Studio as the primary editor for 2D work.
