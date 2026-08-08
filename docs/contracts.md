# Version 2.0 contracts

Every portable document has a `schema` discriminator and integer
`schema_version`. The packaged schemas can be loaded with
`spatial.load_schema(name)`.

## Scene

`Scene.save()` and `Scene.to_dict()` produce `spatial.scene` version 1. The
header stores scene identity, dimensions, and all custom style presets. Nodes
store all common semantic fields, explicit anchors, nested frames,
dependencies, hierarchy, visibility, guide state, role, z-order, and exact
type-specific geometry. Constraints and relations are structured arrays.

`Scene.load()` accepts only this versioned form. Unversioned 1.x generated files
must be regenerated from their Python source. `SceneSchemaError`,
`SceneEncodeError`, and `UnknownNodeTypeError` distinguish malformed schemas,
unsupported encoders, and unknown encoded types.

Use `register_node_codec(tag, node_type, decoder, encoder=...)` for a custom
`Node`. Custom `Component` subclasses do not need a codec after
materialization; they encode as `FrozenComponent`.

## Edit result

Every completed transaction records:

```python
EditResult(
    label=...,
    committed=...,
    diff=...,
    solve_report=...,
    issues=...,
    reason=...,
)
```

Rejected context-manager edits raise `EditRejectedError`, whose `result`
contains the complete rejected diagnostics. Patch-level solve/validation
rejection returns a `PatchResult` with `applied=False`; malformed patch
documents raise and roll back.

## Patch

`spatial.patch` version 1 is experimental. Operations execute in array order
inside one transaction. The current operation set is:

```text
add_node remove_node reparent
move move_to scale rotate edit_handles
set_style set_metadata set_visibility set_role set_z set_anchor
add_relation remove_relation add_constraint remove_constraint
```

`dry_run=True` clones through the lossless scene codec, evaluates the complete
transaction, and returns its projected canvas and diagnostics.

## Canvas, inspection, and feedback

`Scene.render_canvas()` returns `spatial.canvas`, not the 1.x bare list.
Commands provide an `op` discriminator, semantic `id`, node `type`, `z`,
geometry, style, role, guide state, and visibility.

Structured inspection uses `spatial.inspection`. Reactive runner output uses
`spatial.feedback` and distinguishes all rendered paths from the subset whose
bytes changed and were written.
