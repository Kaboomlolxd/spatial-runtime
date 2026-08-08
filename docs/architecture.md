# Spatial Runtime 2.0 architecture

## Authority and lifecycle

An ordinary trusted Python drawing is the canonical source. Executing it
constructs a new in-memory `Scene`; Git owns durable source history. Scene JSON
is a portable snapshot of current state, not a source migration or history
store. Session snapshots, undo, and redo never cross serialization boundaries.

```text
trusted Python source + local imports
                  |
                  v
          Scene public façade
        /          |          \
 transactions   inspection   rendering
      |              |           |
 solve + validate   documents   SVG/PNG/PDF/canvas
      |
 diff + session history
```

## Core scene model

`Scene` owns indexing, hierarchy, spatial queries, measurements, relations,
constraint storage, and render caches. Nodes retain semantic IDs and explicit
parent ownership. Groups, layer groups, components, surfaces, skeletons,
compound and derived shapes remain ordinary indexed hierarchy members.

Internal services type against `SceneProtocol`, a structural contract used by
nodes, constraints, renderers, and inspectors. This prevents those modules from
importing the concrete `Scene` class while keeping `Scene` as the public façade.

## Persistence

`serialization.py` owns the exact node-codec registry and versioned scene
contract. Built-in codecs encode common semantic state plus type-specific
geometry. Unknown tags and unknown custom subclasses fail explicitly.

Custom `Component` instances are materialized before encoding and become
`FrozenComponent` snapshots. These preserve the import-qualified original
class, component/layer metadata, hierarchy, and rendered children without
pretending that generator methods can be reconstructed from JSON.

## Transactions

Direct edits and declarative patches enter the same edit session:

```text
capture before state
      |
apply mutations
      |
solve constraints
      |
validate scene
   /       \
reject     commit
restore    diff + undo state
```

Exceptions, non-convergence, and error-level validation restore the complete
before state. `allow_invalid=True` changes the acceptance policy but never
drops diagnostics. Direct `solve_constraints()` is intentionally outside this
transaction policy.

## Documents and renderers

Public machine-readable output is versioned:

- `spatial.scene` — current semantic scene state;
- `spatial.patch` — experimental atomic mutation request;
- `spatial.canvas` — renderer-neutral commands and capabilities;
- `spatial.inspection` — nodes, constraints, relations, issues, and handles;
- `spatial.feedback` — a reactive cycle, outputs, affected nodes, and errors.

The low-level `canvas_commands()` helper remains an internal list producer.
SVG and canvas fragments are cached using normalized node-state hashes.

## Reactive runtime

`ReactiveRunner` executes source directly, records imported local modules, and
watches all tracked files. A stable-timestamp debounce prevents partial-save
races. Each successful source load defines a fresh session and clears runtime
history.

The last valid scene and artifacts survive execution failures. Outputs are
computed to temporary files and atomically replaced only when their bytes
change. A reactive report distinguishes computed artifacts from files actually
written.

## Studio

`StudioSession` serializes access to the active scene with a shared lock.
`ThreadingHTTPServer` exposes read documents, patch/preview, undo/redo, reload,
snapshot export, and server-sent events. Static assets are package resources
and use browser-native JavaScript without a runtime dependency.

Studio edits are ephemeral overlays on the active scene. The server does not
rewrite source, implement authentication, or create durable history.
