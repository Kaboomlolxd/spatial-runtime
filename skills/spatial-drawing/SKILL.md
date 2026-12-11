---
name: spatial-drawing
description: Create, edit, render, inspect, and iteratively refine semantic drawings with the Python Spatial Runtime. Use for Spatial Runtime scene files, LLM-native drawing requests, persistent scene-graph edits, SVG/PNG/PDF/canvas output, blueprints, spatial validation, or any task that must follow a construct-render-inspect-patch-diff feedback loop.
---

# Spatial Drawing

Use stable semantic objects and measured feedback to build drawings that remain
editable. A finished source file must expose either a module-level `scene` or a
`build_scene()` function returning `Scene`.

## Required workflow

1. Read the existing scene source, nearby examples, and current outputs before
   editing. Preserve IDs and unrelated geometry.
2. Construct or patch semantic nodes. Prefer frames, anchors, relations,
   constraints, components, and seeded generators over scattered coordinates.
3. Run the complete cycle:

   ```powershell
   spatial cycle path/to/scene.py --out-dir path/to/output
   ```

   From a source checkout, set `PYTHONPATH` to `src` and use
   `python -m spatial cycle`.
4. View `render.png` or `render.svg` and `blueprint.svg`. Visual inspection is
   mandatory; successful execution alone is insufficient.
5. Read `inspection.json` and `feedback.json`. Check warnings, hierarchy,
   bounds, relationships, occupancy, composition, and requested measurements.
6. Reason from the rendered and inspected current state. Identify the smallest
   semantic change that resolves the observed issue.
7. Apply targeted edits inside `scene.edit(...)` when changing a live scene.
   Snapshot meaningful before/after states.
8. Run the cycle again and compare the structural diff and, when appearance
   changed, `scene.visual_diff(...)`.
9. Repeat until the requested intent is visible, IDs and dependencies remain
   coherent, and relevant warnings are resolved or explicitly justified.

Read [references/workflow.md](references/workflow.md) for the full loop and
acceptance checks. Read [references/api.md](references/api.md) only when choosing
runtime APIs.
For model prompting, staged construction, and SVG compatibility direction,
read [../../docs/llm-authoring.md](../../docs/llm-authoring.md).

## Construction rules

- Give every meaningful object a stable, descriptive hierarchical ID.
- Pass `parent=...` when creating nested groups or adding nodes; construction
  order does not infer hierarchy.
- Separate `structural`, `detail`, and `guide` roles. Guides do not render.
- Assign deliberate `z` values to overlapping layers. Rendering is globally
  ordered by `(z, full_id)`; a group does not implicitly offset child layers.
- Tag the main subject or its group `focal`. Read `feedback.json`'s
  `composition` object for its bounds, canvas ratios, margins, palette, and
  advisory hints. Use those measurements to fix scale and framing before
  adding small detail. A full-canvas filled rectangle is treated as background;
  other backgrounds can use the `background` tag.
- Use a deterministic seed for scatter, noise, clusters, and variation.
- Attach relationships and dependencies explicitly; do not encode meaning only
  in comments.
- Use scoped `scene.view(...)`, `find(...)`, or `query(...)` when the full scene
  is too large.
- Preserve existing styles and semantic intent unless the request changes them.
- Never rewrite the whole drawing to fix a local issue.
- Do not declare completion without viewing the final render and blueprint. If
  SVG viewing is unavailable, inspect its annotated content and state that
  limitation explicitly.

## Delivery

Run the relevant tests, report output paths, summarize warnings and deliberate
limitations, and state which structural and visual checks passed.
