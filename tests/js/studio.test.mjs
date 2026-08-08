import assert from "node:assert/strict";
import test from "node:test";
import {escapeHtml, makePatch, parseHandleValue} from "../../src/spatial/studio_assets/core.js";

test("makePatch emits the experimental patch envelope", () => {
  const patch = makePatch("Move", [{op: "move", target: "dot", dx: 1, dy: 2}]);
  assert.equal(patch.schema, "spatial.patch");
  assert.equal(patch.schema_version, 1);
  assert.equal(patch.operations[0].target, "dot");
});

test("handle values parse as JSON and labels are escaped", () => {
  assert.deepEqual(parseHandleValue("[1, 2]"), [1, 2]);
  assert.equal(escapeHtml("<dot>"), "&lt;dot&gt;");
});
