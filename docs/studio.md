# Local Studio

Start the experimental Studio with:

```powershell
spatial studio DRAWING.py --host 127.0.0.1 --port 8765 --open
```

The page contains a searchable semantic tree, role filter, SVG/blueprint
viewport, node properties, handle editors, diagnostics, solver state,
composition feedback, structural diff, changed-node highlighting, and
pixel-diff overlay. Tag a subject or group `focal` to measure its framing.
The Composition guides toggle shows thirds and focal bounds on the canvas.
Selecting a rendered element uses its `data-spatial-id`. Dragging emits a
`move` patch; property and handle edits emit their corresponding atomic
operations.

The server exposes:

```text
GET  /api/status
GET  /api/scene
GET  /api/canvas
GET  /api/inspection
GET  /api/svg
GET  /api/blueprint
GET  /api/diff.png
GET  /api/export
GET  /api/events
POST /api/patch
POST /api/preview
POST /api/undo
POST /api/redo
POST /api/reload
```

`/api/events` is a server-sent event stream for source changes, successful
render/reload work, validation changes, patches, undo/redo, and execution
failures.

Studio runs drawing files as trusted local Python. It has no security boundary,
authentication, user accounts, or permission model. Patches mutate only the
active in-memory scene. A source reload discards those edits and clears
undo/redo. Snapshot export downloads the current versioned scene document but
does not create durable server-side history.
