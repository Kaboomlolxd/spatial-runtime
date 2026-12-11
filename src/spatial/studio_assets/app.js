import {escapeHtml, makePatch, parseHandleValue} from "/core.js";

const state = {
  status: null,
  inspection: null,
  nodes: new Map(),
  selectedId: null,
  blueprint: false,
  roleVisibility: new Map([
    ["normal", true],
    ["structural", true],
    ["detail", true],
    ["guide", false],
  ]),
};

const $ = (selector) => document.querySelector(selector);
const elements = {
  source: $("#source-label"),
  status: $("#status-pill"),
  tree: $("#scene-tree"),
  count: $("#node-count"),
  search: $("#search-input"),
  svgHost: $("#svg-host"),
  empty: $("#empty-state"),
  selection: $("#selection-label"),
  pixelRatio: $("#pixel-ratio"),
  diffToggle: $("#diff-toggle"),
  diffImage: $("#diff-image"),
  compositionToggle: $("#composition-toggle"),
  compositionList: $("#composition-list"),
  inspectorTitle: $("#inspector-title"),
  inspectorEmpty: $("#inspector-empty"),
  inspectorContent: $("#inspector-content"),
  nodeJson: $("#node-json"),
  style: $("#style-input"),
  z: $("#z-input"),
  visible: $("#visible-input"),
  handles: $("#handles"),
  diagnostics: $("#diagnostics-list"),
  undo: $("#undo-button"),
  redo: $("#redo-button"),
  toast: $("#toast"),
};

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: options.body
      ? {"Content-Type": "application/json", ...(options.headers || {})}
      : options.headers,
  });
  const contentType = response.headers.get("content-type") || "";
  const body = contentType.includes("json") ? await response.json() : await response.text();
  if (!response.ok) throw new Error(body.error || `Request failed (${response.status})`);
  return body;
}

async function refresh() {
  try {
    const [status, inspection] = await Promise.all([
      api("/api/status"),
      api("/api/inspection").catch(() => null),
    ]);
    state.status = status;
    state.inspection = inspection;
    elements.source.textContent = status.source;
    elements.status.textContent = status.error ? "Source error" : "Ready";
    elements.status.className = `status-pill ${status.error ? "error" : "ready"}`;
    elements.empty.hidden = Boolean(inspection);
    elements.svgHost.hidden = !inspection;
    elements.undo.disabled = !status.can_undo;
    elements.redo.disabled = !status.can_redo;
    renderDiagnostics();
    if (!inspection) {
      renderComposition();
      return;
    }
    indexNodes();
    renderComposition();
    renderTree();
    await refreshSvg();
    if (state.selectedId && state.nodes.has(state.selectedId)) selectNode(state.selectedId);
    else clearSelection();
    if (status.changed_pixel_ratio != null) {
      elements.pixelRatio.textContent = `${(status.changed_pixel_ratio * 100).toFixed(2)}% pixels changed`;
      elements.diffImage.src = `/api/diff.png?t=${Date.now()}`;
    } else {
      elements.pixelRatio.textContent = "";
      elements.diffImage.removeAttribute("src");
    }
  } catch (error) {
    elements.status.textContent = "Disconnected";
    elements.status.className = "status-pill error";
    showToast(error.message);
  }
}

function indexNodes() {
  state.nodes.clear();
  const visit = (node, parent = null) => {
    node.parentId = parent;
    state.nodes.set(node.full_id || node.id, node);
    for (const child of node.children || []) visit(child, node.full_id || node.id);
  };
  for (const node of state.inspection.nodes || []) visit(node);
  elements.count.textContent = state.nodes.size;
}

function renderTree() {
  const query = elements.search.value.trim().toLowerCase();
  elements.tree.replaceChildren();
  const roots = (state.inspection.nodes || []).filter((node) => matchesTree(node, query));
  for (const root of roots) elements.tree.append(treeNode(root, query));
}

function matchesTree(node, query) {
  const id = (node.full_id || node.id).toLowerCase();
  return !query || id.includes(query) || (node.children || []).some((child) => matchesTree(child, query));
}

function treeNode(node, query) {
  const id = node.full_id || node.id;
  const wrapper = document.createElement("div");
  wrapper.className = "tree-item";
  const row = document.createElement("button");
  row.className = `tree-row${id === state.selectedId ? " selected" : ""}`;
  row.dataset.id = id;
  const branch = (node.children || []).length ? "▾" : "·";
  row.innerHTML = `<span>${branch}</span><span>${escapeHtml(node.id)}</span><span class="type">${escapeHtml(node.type)}</span>`;
  row.addEventListener("click", () => selectNode(id));
  wrapper.append(row);
  const children = (node.children || []).filter((child) => matchesTree(child, query));
  if (children.length) {
    const childHost = document.createElement("div");
    childHost.className = "tree-children";
    for (const child of children) childHost.append(treeNode(child, query));
    wrapper.append(childHost);
  }
  return wrapper;
}

async function refreshSvg() {
  const query = state.blueprint ? "?blueprint=1" : "";
  elements.svgHost.innerHTML = await api(`/api/svg${query}`);
  const svg = elements.svgHost.querySelector("svg");
  if (!svg) return;
  svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
  for (const item of svg.querySelectorAll("[data-spatial-id]")) {
    item.addEventListener("click", (event) => {
      event.stopPropagation();
      selectNode(item.dataset.spatialId);
    });
  }
  svg.addEventListener("click", (event) => {
    if (event.target === svg) clearSelection();
  });
  installDrag(svg);
  applyRoleFilters();
  highlightSelection();
  renderCompositionOverlay();
}

function renderComposition() {
  const host = elements.compositionList;
  host.replaceChildren();
  const report = state.status?.composition;
  if (!report) {
    host.textContent = "No scene is available.";
    return;
  }
  const stat = (label, value) => {
    const row = document.createElement("div");
    row.className = "composition-stat";
    const name = document.createElement("span");
    name.textContent = label;
    const number = document.createElement("strong");
    number.textContent = value;
    row.append(name, number);
    host.append(row);
  };
  const percent = (value) => `${Math.round(value * 100)}%`;
  if (report.focal) {
    stat("Focal size", `${percent(report.focal.width_ratio)} × ${percent(report.focal.height_ratio)}`);
    stat("Focal margins", Object.values(report.focal.margins).map(percent).join(" / "));
  } else if (report.foreground) {
    stat("Foreground size", `${percent(report.foreground.width_ratio)} × ${percent(report.foreground.height_ratio)}`);
  }
  stat("Fill colors", String(report.palette.length));
  stat("Line widths", report.stroke_widths.map(String).join(", ") || "None");
  for (const hint of report.hints) {
    const entry = document.createElement("div");
    entry.className = "composition-hint";
    if (hint.target && state.nodes.has(hint.target)) {
      const button = document.createElement("button");
      button.textContent = hint.message;
      button.addEventListener("click", () => selectNode(hint.target));
      entry.append(button);
    } else {
      entry.textContent = hint.message;
    }
    host.append(entry);
  }
}

function renderCompositionOverlay() {
  elements.svgHost.querySelector(".composition-overlay")?.remove();
  if (!elements.compositionToggle.checked || !state.status?.composition) return;
  const {width, height} = state.status.composition.canvas;
  const ns = "http://www.w3.org/2000/svg";
  const renderedSvg = elements.svgHost.querySelector("svg:not(.composition-overlay)");
  if (!renderedSvg) return;
  const overlay = document.createElementNS(ns, "svg");
  overlay.classList.add("composition-overlay");
  overlay.setAttribute("viewBox", `0 0 ${width} ${height}`);
  overlay.setAttribute("preserveAspectRatio", "xMidYMid meet");
  overlay.setAttribute("aria-hidden", "true");
  const line = (x1, y1, x2, y2) => {
    const item = document.createElementNS(ns, "line");
    for (const [key, value] of Object.entries({x1, y1, x2, y2})) item.setAttribute(key, value);
    item.setAttribute("stroke", "#35a9d4");
    item.setAttribute("stroke-width", String(Math.max(width, height) / 900));
    item.setAttribute("stroke-dasharray", "5 7");
    item.setAttribute("opacity", ".72");
    overlay.append(item);
  };
  for (const fraction of [1 / 3, 2 / 3]) {
    line(width * fraction, 0, width * fraction, height);
    line(0, height * fraction, width, height * fraction);
  }
  const bounds = state.status.composition.focal?.bounds;
  if (bounds) {
    const box = document.createElementNS(ns, "rect");
    box.setAttribute("x", bounds[0]);
    box.setAttribute("y", bounds[1]);
    box.setAttribute("width", bounds[2] - bounds[0]);
    box.setAttribute("height", bounds[3] - bounds[1]);
    box.setAttribute("fill", "none");
    box.setAttribute("stroke", "#7ce5c4");
    box.setAttribute("stroke-width", String(Math.max(width, height) / 500));
    overlay.append(box);
  }
  // Keep guide coordinates in the same SVG viewport as the artwork.
  const hostBounds = elements.svgHost.getBoundingClientRect();
  const artworkBounds = renderedSvg.getBoundingClientRect();
  const sourceRatio = width / height;
  const fittedWidth = Math.min(artworkBounds.width, artworkBounds.height * sourceRatio);
  const fittedHeight = fittedWidth / sourceRatio;
  overlay.style.left = `${artworkBounds.left - hostBounds.left + (artworkBounds.width - fittedWidth) / 2}px`;
  overlay.style.top = `${artworkBounds.top - hostBounds.top + (artworkBounds.height - fittedHeight) / 2}px`;
  overlay.style.width = `${fittedWidth}px`;
  overlay.style.height = `${fittedHeight}px`;
  elements.svgHost.append(overlay);
}

function selectNode(id) {
  const node = state.nodes.get(id);
  if (!node) return;
  state.selectedId = id;
  elements.selection.textContent = id;
  elements.inspectorTitle.textContent = node.id;
  elements.inspectorEmpty.hidden = true;
  elements.inspectorContent.hidden = false;
  elements.nodeJson.textContent = JSON.stringify(node, null, 2);
  elements.style.value = JSON.stringify(node.style || {}, null, 2);
  elements.z.value = node.z ?? 0;
  elements.visible.checked = node.visible !== false;
  renderHandles(node);
  renderTree();
  highlightSelection();
}

function clearSelection() {
  state.selectedId = null;
  elements.selection.textContent = "No selection";
  elements.inspectorTitle.textContent = "Nothing selected";
  elements.inspectorEmpty.hidden = false;
  elements.inspectorContent.hidden = true;
  renderTree();
  highlightSelection();
}

function highlightSelection() {
  for (const item of elements.svgHost.querySelectorAll("[data-spatial-id]")) {
    item.classList.toggle("selected-node", item.dataset.spatialId === state.selectedId);
  }
}

function renderHandles(node) {
  elements.handles.replaceChildren();
  const handles = node.handles || {};
  if (!Object.keys(handles).length) {
    elements.handles.textContent = "No editable handles exposed.";
    return;
  }
  for (const [name, handle] of Object.entries(handles)) {
    const row = document.createElement("div");
    row.className = "handle-row";
    const label = document.createElement("span");
    label.textContent = name;
    const input = document.createElement("input");
    input.value = JSON.stringify(handle.value);
    const button = document.createElement("button");
    button.textContent = "Set";
    button.addEventListener("click", async () => {
      try {
        const value = parseHandleValue(input.value);
        await applyOperations([{"op": "edit_handles", target: state.selectedId, handles: {[name]: value}}], `Edit ${name}`);
      } catch (error) { showToast(error.message); }
    });
    row.append(label, input, button);
    elements.handles.append(row);
  }
}

async function applyOperations(operations, label = "Studio edit", preview = false) {
  const patch = makePatch(label, operations);
  const result = await api(preview ? "/api/preview" : "/api/patch", {
    method: "POST",
    body: JSON.stringify(patch),
  });
  if (!preview) {
    showToast(result.applied ? label : result.edit.reason || "Edit rejected");
    await refresh();
  }
  return result;
}

function installDrag(svg) {
  let drag = null;
  svg.addEventListener("pointerdown", (event) => {
    const item = event.target.closest("[data-spatial-id]");
    if (!item) return;
    const id = item.dataset.spatialId;
    selectNode(id);
    const point = clientToSvg(svg, event.clientX, event.clientY);
    drag = {id, point};
    item.setPointerCapture?.(event.pointerId);
  });
  svg.addEventListener("pointerup", async (event) => {
    if (!drag) return;
    const point = clientToSvg(svg, event.clientX, event.clientY);
    const dx = point.x - drag.point.x;
    const dy = point.y - drag.point.y;
    const id = drag.id;
    drag = null;
    if (Math.abs(dx) + Math.abs(dy) > .01) {
      try { await applyOperations([{op: "move", target: id, dx, dy}], `Move ${id}`); }
      catch (error) { showToast(error.message); }
    }
  });
}

function clientToSvg(svg, x, y) {
  const point = svg.createSVGPoint();
  point.x = x; point.y = y;
  const transformed = point.matrixTransform(svg.getScreenCTM().inverse());
  return {x: transformed.x, y: transformed.y};
}

function applyRoleFilters() {
  for (const [id, node] of state.nodes) {
    const visible = state.roleVisibility.get(node.role || "normal") !== false;
    const item = elements.svgHost.querySelector(`[data-spatial-id="${cssEscape(id)}"]`);
    if (item) item.style.display = visible ? "" : "none";
  }
}

function renderDiagnostics() {
  elements.diagnostics.replaceChildren();
  if (state.status?.error) {
    const entry = diagnostic("error", `${state.status.error.type}: ${state.status.error.message}`);
    elements.diagnostics.append(entry);
  }
  for (const issue of state.status?.validation || []) {
    elements.diagnostics.append(diagnostic(issue.severity.toLowerCase(), `${issue.node_id}: ${issue.message}`));
  }
  if (!elements.diagnostics.children.length) {
    elements.diagnostics.append(diagnostic("ok", "Scene is valid. No diagnostics."));
  }
}

function diagnostic(kind, message) {
  const entry = document.createElement("div");
  entry.className = `diagnostic ${kind}`;
  entry.textContent = message;
  return entry;
}

function showToast(message) {
  elements.toast.textContent = message;
  elements.toast.hidden = false;
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => { elements.toast.hidden = true; }, 2600);
}

function cssEscape(value) {
  return globalThis.CSS?.escape ? CSS.escape(value) : value.replace(/["\\]/g, "\\$&");
}

elements.search.addEventListener("input", renderTree);
for (const input of document.querySelectorAll("[data-role]")) {
  input.addEventListener("change", () => {
    state.roleVisibility.set(input.dataset.role, input.checked);
    applyRoleFilters();
  });
}
$("#render-mode").addEventListener("click", async () => {
  state.blueprint = false;
  $("#render-mode").classList.add("active");
  $("#blueprint-mode").classList.remove("active");
  await refreshSvg();
});
$("#blueprint-mode").addEventListener("click", async () => {
  state.blueprint = true;
  $("#blueprint-mode").classList.add("active");
  $("#render-mode").classList.remove("active");
  await refreshSvg();
});
elements.diffToggle.addEventListener("change", () => {
  elements.diffImage.classList.toggle("visible", elements.diffToggle.checked && Boolean(elements.diffImage.src));
});
elements.compositionToggle.addEventListener("change", renderCompositionOverlay);
window.addEventListener("resize", renderCompositionOverlay);
elements.undo.addEventListener("click", async () => { await api("/api/undo", {method: "POST"}); await refresh(); });
elements.redo.addEventListener("click", async () => { await api("/api/redo", {method: "POST"}); await refresh(); });
$("#reload-button").addEventListener("click", async () => { await api("/api/reload", {method: "POST"}); await refresh(); });
$("#move-button").addEventListener("click", async () => {
  if (!state.selectedId) return;
  await applyOperations([{op: "move", target: state.selectedId, dx: Number($("#move-x").value), dy: Number($("#move-y").value)}], `Move ${state.selectedId}`);
});
$("#z-button").addEventListener("click", async () => {
  if (!state.selectedId) return;
  await applyOperations([{op: "set_z", target: state.selectedId, z: Number(elements.z.value)}], `Set z for ${state.selectedId}`);
});
elements.visible.addEventListener("change", async () => {
  if (!state.selectedId) return;
  await applyOperations([{op: "set_visibility", target: state.selectedId, visible: elements.visible.checked}], `Toggle ${state.selectedId}`);
});
$("#style-button").addEventListener("click", async () => {
  if (!state.selectedId) return;
  try {
    const style = JSON.parse(elements.style.value);
    await applyOperations([{op: "set_style", target: state.selectedId, style}], `Style ${state.selectedId}`);
  } catch (error) { showToast(error.message); }
});

const events = new EventSource("/api/events");
for (const event of ["source", "patch", "history"]) events.addEventListener(event, refresh);
events.onerror = () => {
  elements.status.textContent = "Reconnecting";
  elements.status.className = "status-pill pending";
};

refresh();

export {api, applyOperations, escapeHtml};
