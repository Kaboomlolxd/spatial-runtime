# Spatial Runtime 2.0 feature matrix

“Stable” means the 2.0 contract is intended to remain compatible within the
major release. “Experimental” means available and tested, but interaction or
payload details may evolve.

| Capability | Status | Contract |
|---|---|---|
| Semantic scene graph | Stable | Indexed hierarchy, stable IDs, roles, metadata, dependencies |
| Versioned scene JSON | Stable | Lossless current-state `spatial.scene` snapshot |
| Built-in node codecs | Stable | Exact primitive, compound, derived, surface, skeleton, group and frozen-component codecs |
| Strict edits | Stable | Atomic mutation, solve, validate, diff, rollback |
| Validation | Stable | Error-level structural/reference/numeric checks and spatial warnings |
| Constraints | Stable | Align, offset, distance, inside, minimum-gap, parallel/perpendicular |
| Relations | Stable | Structured source/target/parameter records |
| Session history | Stable | Snapshots and undo/redo; never serialized |
| SVG renderer | Stable | Deterministic vector output with semantic IDs |
| PNG renderer | Stable | Deterministic zero-dependency raster output |
| PDF renderer | Stable | Deterministic vector output |
| Canvas document | Stable | Versioned commands with operation, ID, geometry, style and semantics |
| Inspection document | Stable | Versioned hierarchy, handles, constraints, relations, issues and capabilities |
| Reactive feedback | Stable | Versioned artifact, affected-node and exception reporting |
| Reactive execution | Stable | Local import tracking, debounce, last-good recovery, atomic unchanged-write suppression |
| Fragment caches | Stable | Normalized per-node SVG/canvas caches |
| Declarative patches | Experimental | Atomic operations and cloned dry-run preview |
| Local Studio | Experimental | Stdlib HTTP/SSE server and packaged browser UI |
| Editable handles | Stable | Semantic scalar/point edits through Python and patches |
| Semantic queries | Stable | Structured filters and restricted natural-language lookup |
| Measurements/occupancy | Stable | Distance, angles, overlap, area, containment and token-efficient grids |
| Frames and anchors | Stable | Nested coordinate frames and named semantic anchors |
| Geometry families | Stable | Primitives, paths, compounds, derived regions, skeletons and surfaces |
| Procedural systems | Stable | Seeded variation, distributions, fields, grammar and perspective |
| Multi-user collaboration | Excluded | Not part of 2.0 |
| Authentication/permissions | Excluded | Trusted local runtime; caller supplies isolation if needed |
| Source rewriting | Excluded | Python source is never modified by Studio |
| Durable Studio history | Excluded | Git is the durable source history mechanism |
