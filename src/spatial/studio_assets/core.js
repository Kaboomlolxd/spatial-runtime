export function makePatch(label, operations) {
  if (!Array.isArray(operations) || operations.length === 0) {
    throw new TypeError("A Studio patch requires operations");
  }
  return {
    schema: "spatial.patch",
    schema_version: 1,
    label: label || "Studio edit",
    operations,
  };
}

export function parseHandleValue(value) {
  return JSON.parse(value);
}

export function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;",
  })[character]);
}
