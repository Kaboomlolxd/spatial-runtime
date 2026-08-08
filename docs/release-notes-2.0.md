# Spatial Runtime 2.0.0

Spatial Runtime 2.0.0 is a beta release centered on correctness, editing
ergonomics, observability, and performance.

Breaking changes:

- scene JSON now requires the versioned `spatial.scene` contract;
- canvas rendering now returns a `spatial.canvas` document instead of a list;
- edits reject and roll back on solver non-convergence or error validation;
- unknown node types and malformed schemas fail explicitly;
- 1.x scene JSON has no automatic migration path.

New stable capabilities include exact built-in codecs, frozen component
snapshots, structured constraints/relations, rich validation, versioned
inspection/feedback, imported-file reactive watching, last-good recovery,
atomic unchanged-write suppression, and per-node SVG/canvas caches.

The declarative patch protocol and dependency-free local Studio ship as
experimental. Python drawings remain trusted canonical source, session history
is non-durable, and Git remains the recommended history mechanism.
