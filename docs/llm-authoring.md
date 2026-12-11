# LLM friendly drawing

## The main constraint

Models have seen far more SVG, HTML, CSS, and ordinary Python than they have
seen Spatial Runtime. Familiar syntax lowers the chance of malformed output,
but it does not give a model visual judgement. A model can produce valid SVG
that still has poor proportions, weak posing, or too much detail.

The best approach is to use familiar input formats, keep a small set of tested
visual building blocks, and give the model a render and a way to measure the
result.

## Recommended direction

Keep the semantic scene graph as the canonical editable state. Add an
SVG-compatible authoring and import path for a deliberately limited set of
features. Map SVG `g` elements to scene groups, standard shapes to scene nodes,
IDs to stable semantic IDs, and `data-role` or a small metadata block to roles
such as `focal`, `background`, `structural`, and `detail`.

Support the common core first: `svg`, `g`, `rect`, `circle`, `ellipse`, `line`,
`polyline`, `polygon`, `path`, and `text`; `viewBox`, transforms, fill, stroke,
stroke width, opacity, and basic line caps. Return clear diagnostics for
unsupported filters, masks, clipping, CSS selectors, external assets, and path
commands the importer cannot preserve. Do not silently discard those features.

Treat imported SVG as a front end. Parse it into the same semantic scene and
emit SVG from that scene. Avoid keeping two editable sources of truth. Start
with common primitive tags and add full SVG path support only when path editing
and round trips can preserve geometry exactly.

## Use a staged prompt-to-drawing loop

Give the model a short visual brief before asking it to place nodes:

```json
{
  "subject": "a red fox curled up asleep",
  "style": "simple warm editorial illustration",
  "canvas": {"width": 800, "height": 600},
  "composition": "large central subject, low point of view",
  "palette": ["rust", "cream", "deep brown", "muted sage"],
  "focal": "fox",
  "avoid": ["tiny decorative marks", "photorealistic detail"]
}
```

Then ask for a small number of semantic layers in this order:

1. Background and large silhouette.
2. Main masses and pose.
3. Features that make the subject recognizable.
4. Light, shadow, and only the details that help the brief.

Render after the silhouette and again after the details. Inspect the image at
thumbnail size. Compare the render to the written brief, not only to geometry
checks. Use stable IDs and patch the smallest region that is visibly wrong.

## Make the model's context compact

Avoid sending a full scene dump on every edit. Provide the model with:

- the brief and canvas dimensions;
- a thumbnail render;
- the selected group's IDs, types, bounds, layer depths, and styles;
- composition ratios and validation warnings; and
- the allowed patch operations with one or two valid examples.

Use `scene.inspect(target, detail="summary")` to focus context. Use a full
inspection only when the model needs handles or exact geometry. Use the
versioned `spatial.patch` document for edits so changes are small, explicit,
and atomic. Re-render and send the image plus changed-node list after applying
the patch.

## Keep a small tested visual vocabulary

Reusable subject components are more useful than a large collection of obscure
geometry operations. Start with well-composed examples for common subjects and
tasks, such as a face, a standing figure, an icon, a labeled diagram, and a
simple chart. Each component should have a frame, meaningful anchors, explicit
layer depths, and named parameters for proportions and style.

Put complete input/output pairs in the drawing skill. Include successful
renders and at least one example of a common failure with its correction.
Prefer short examples that demonstrate one technique over a gallery of API
names.

## Keep 2D and 3D separate

Three.js is familiar to many code models and is a good target for true 3D
objects, cameras, lighting, and materials. For 2D illustration, SVG is a closer
match to the desired output and already renders in the browser. A Three.js
renderer does not improve the model's understanding of composition. It adds a
second geometry model, a camera, and more decisions about depth.

If 3D is needed, export the same semantic scene through a separate Three.js
adapter. Keep SVG as the authoring and display path for 2D scenes.

## Fine tuning is a later step

Do not start by fine tuning a model on raw drawing code. First build a set of
briefs, canonical scenes, renders, and corrected patch sequences. This gives
clear examples for a skill or prompt and a repeatable evaluation set. Fine tune
only if the same failure remains after the model has familiar SVG output,
tested components, visual feedback, and a constrained edit protocol.
