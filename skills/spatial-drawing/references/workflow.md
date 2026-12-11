# Spatial drawing feedback loop

## 1. Orient

Read the source and inspect the output directory. If output exists, view both the
final render and the blueprint before modifying code. Establish:

- requested intent and canvas size;
- stable node IDs and component boundaries;
- frames, anchors, relations, and constraints already in use;
- current warnings and known snapshots;
- structural versus decorative geometry.

For a new repository scene, use `examples/complete_scene.py` as the broad API
reference and `examples/portrait.py` as the component/layer reference when they
are available.

For an unfamiliar scene, run:

```powershell
spatial run drawing.py --inspect --occupancy
```

## 2. Construct semantically

Build large-to-small:

1. canvas and major groups;
2. local frames and non-rendering guides;
3. structural skeletons, surfaces, silhouettes, or perspective masses;
4. relationships and constraints;
5. detail geometry and procedural distributions;
6. semantic styles and validation metadata.

Stable IDs are part of the interface. Keep them across revisions. Prefer
`hero.head.left_eye` over anonymous generated names for objects an agent may
need to edit later.

Use `Frame.point()` and child frames for proportional placement. Use named
anchors, `scene.relate`, `scene.place`, and persistent constraints to express
why an object is located somewhere. Use raw coordinates where they are the
clearest local representation, not as a substitute for structure.

Pass `parent=...` explicitly for nested groups and nodes. Assign `z` deliberately
to overlapping layers: renderers sort globally by `(z, full_id)`, and parent
group `z` is not inherited by children. Component `@layer(z=...)` assigns its
default `z` to generated descendants, including those in nested groups. Do not
rely on lexical ID order for visual stacking.

## 3. Render and view

Run:

```powershell
spatial cycle drawing.py --out-dir out
```

This produces:

- `render.svg`: editable vector result;
- `render.png`: deterministic visual QA image;
- `render.pdf`: vector document;
- `canvas.json`: renderer-neutral commands;
- `blueprint.svg`: IDs, bounds, frames, anchors, dependencies, relations;
- `inspection.json`: structured scene state and warnings;
- `feedback.json`: workflow summary, occupancy, composition, warnings, and affected nodes.

Open/view `render.png` or `render.svg` and `blueprint.svg`. Check composition,
cropping, layering, unwanted overlap, density, continuity, and whether the
requested visual intent is actually visible.

If no SVG viewer is available, inspect blueprint annotations textually (IDs,
bounds, frames, anchors, dependency lines, and relation arrows), view the PNG
render, and record that the blueprint could not be visually loaded.

## 4. Inspect and measure

Read `inspection.json` and `feedback.json`. Use focused runtime queries when
needed:

```python
scene.inspect("hero.head", detail="full")
scene.view(["hero.head.left_eye", "hero.head.right_eye"]).inspect()
scene.occupancy("hero")
scene.validate()
scene.measure("distance", "hero.head.left_eye.center", "hero.head.right_eye.center")
scene.measure("overlap_ratio", "foreground", "subject")
scene.proportions("hero.head")
scene.dependencies("hero.head.highlight")
```

Treat a warning as evidence to investigate, not as text to suppress. Resolve
canvas overflow, protected occlusion, missing required coverage, and collisions
unless they are deliberate and encoded with occlusion metadata.

## 5. Patch transactionally

Make the smallest meaningful edit:

```python
scene.snapshot("before-eye-adjustment")

with scene.edit("raise the left eye 3 px") as edit:
    edit["hero.head.left_eye"].move(dy=-3)

scene.snapshot("after-eye-adjustment")
```

Avoid replacing parents or regenerated collections when a handle, parameter,
anchor, component layer, relation, or modifier can express the change. Preserve
seeds and IDs. Never mix unrelated cleanup into a visual correction.

## 6. Diff and repeat

Use:

```python
print(scene.diff("before-eye-adjustment", "after-eye-adjustment"))
visual = scene.visual_diff("before-eye-adjustment", "after-eye-adjustment")
print(visual.changed_pixel_ratio, visual.changed_nodes)
visual.diff_image.save_png("out/eye-adjustment-diff.png")
```

Confirm the structural diff contains only intended nodes. View the new render
and blueprint, then re-read warnings and occupancy. Repeat the loop whenever the
output is visually wrong, structurally incoherent, or under-specified.

## Completion gate

Stop only when:

- the requested visual result is visible in the final render;
- the blueprint shows coherent IDs, frames, and dependencies;
- the inspection state matches the source intent;
- relevant warnings are cleared or documented as deliberate;
- structural diffs contain no unrelated edits;
- visual diffs are proportionate to the requested change;
- deterministic generators have explicit stable seeds;
- tests and the final `spatial cycle` pass.
