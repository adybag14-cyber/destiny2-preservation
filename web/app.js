const state = {
  stats: null,
  query: "hand cannon",
  type: "DestinyInventoryItemDefinition",
  limit: 25,
  offset: 0,
  selected: null,
  selectedJson: null,
  activeTab: "references",
};

const els = {
  snapshotLine: document.getElementById("snapshotLine"),
  definitionCount: document.getElementById("definitionCount"),
  referenceCount: document.getElementById("referenceCount"),
  entityTypeCount: document.getElementById("entityTypeCount"),
  searchForm: document.getElementById("searchForm"),
  queryInput: document.getElementById("queryInput"),
  typeSelect: document.getElementById("typeSelect"),
  prevButton: document.getElementById("prevButton"),
  nextButton: document.getElementById("nextButton"),
  resultStatus: document.getElementById("resultStatus"),
  resultList: document.getElementById("resultList"),
  detailType: document.getElementById("detailType"),
  detailName: document.getElementById("detailName"),
  detailDescription: document.getElementById("detailDescription"),
  detailMeta: document.getElementById("detailMeta"),
  copyJsonButton: document.getElementById("copyJsonButton"),
  referencesPanel: document.getElementById("referencesPanel"),
  referencedByPanel: document.getElementById("referencedByPanel"),
  jsonPanel: document.getElementById("jsonPanel"),
};

async function fetchJson(path) {
  const response = await fetch(path, { headers: { Accept: "application/json" } });
  if (!response.ok) {
    throw new Error(`${response.status} ${response.statusText}`);
  }
  return response.json();
}

function formatNumber(value) {
  return Number(value || 0).toLocaleString();
}

function setText(node, value) {
  node.textContent = value == null || value === "" ? "-" : String(value);
}

function clear(node) {
  while (node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

function emptyMessage(text) {
  const div = document.createElement("div");
  div.className = "empty";
  div.textContent = text;
  return div;
}

function errorMessage(text) {
  const div = document.createElement("div");
  div.className = "error";
  div.textContent = text;
  return div;
}

function option(value, label) {
  const item = document.createElement("option");
  item.value = value;
  item.textContent = label;
  return item;
}

function renderStats(stats) {
  state.stats = stats;
  setText(els.definitionCount, formatNumber(stats.definition_count));
  setText(els.referenceCount, formatNumber(stats.reference_count));
  setText(els.entityTypeCount, formatNumber(stats.entity_type_count));

  const snapshot = stats.snapshots && stats.snapshots[0];
  els.snapshotLine.textContent = snapshot
    ? `${snapshot.version} / ${snapshot.language} / ${snapshot.fetched_at}`
    : "No snapshot metadata available";

  clear(els.typeSelect);
  els.typeSelect.appendChild(option("", "All definition types"));
  for (const row of stats.by_type || []) {
    els.typeSelect.appendChild(option(row.entity_type, `${row.entity_type} (${formatNumber(row.definitions)})`));
  }
  els.typeSelect.value = state.type;
}

function resultButton(definition) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "result-item";
  button.dataset.entityType = definition.entity_type;
  button.dataset.hash = definition.hash_unsigned;

  const title = document.createElement("div");
  title.className = "result-title";
  const name = document.createElement("span");
  name.textContent = definition.name || "(unnamed definition)";
  const hash = document.createElement("span");
  hash.className = "hash";
  hash.textContent = definition.hash_unsigned;
  title.append(name, hash);

  const type = document.createElement("div");
  type.className = "result-type";
  type.textContent = definition.entity_type;

  const desc = document.createElement("div");
  desc.className = "result-desc";
  desc.textContent = definition.description || "No public description.";

  button.append(title, type, desc);
  button.addEventListener("click", () => loadDefinition(definition.entity_type, definition.hash_unsigned));
  return button;
}

function renderResults(definitions) {
  clear(els.resultList);
  if (!definitions.length) {
    els.resultList.appendChild(emptyMessage("No matching definitions."));
  } else {
    for (const definition of definitions) {
      els.resultList.appendChild(resultButton(definition));
    }
  }

  const start = definitions.length ? state.offset + 1 : 0;
  const end = state.offset + definitions.length;
  els.resultStatus.textContent = `${formatNumber(start)}-${formatNumber(end)}`;
  els.prevButton.disabled = state.offset === 0;
  els.nextButton.disabled = definitions.length < state.limit;
}

async function search() {
  els.resultStatus.textContent = "Searching...";
  const params = new URLSearchParams();
  if (state.type) params.set("type", state.type);
  if (state.query) params.set("q", state.query);
  params.set("limit", state.limit);
  params.set("offset", state.offset);
  try {
    const data = await fetchJson(`/definitions?${params.toString()}`);
    renderResults(data.definitions || []);
  } catch (error) {
    clear(els.resultList);
    els.resultList.appendChild(errorMessage(`Search failed: ${error.message}`));
  }
}

function metaItem(label, value) {
  const wrapper = document.createElement("div");
  const dt = document.createElement("dt");
  const dd = document.createElement("dd");
  dt.textContent = label;
  dd.textContent = value == null || value === "" ? "-" : String(value);
  wrapper.append(dt, dd);
  return wrapper;
}

function renderDetail(definition) {
  state.selected = definition;
  state.selectedJson = definition.definition;
  setText(els.detailType, definition.entity_type);
  setText(els.detailName, definition.name || "(unnamed definition)");
  setText(els.detailDescription, definition.description || "No public description.");
  clear(els.detailMeta);
  els.detailMeta.append(
    metaItem("Unsigned hash", definition.hash_unsigned),
    metaItem("Signed hash", definition.hash_signed),
    metaItem("Language", definition.language),
    metaItem("Version", definition.version)
  );
  els.jsonPanel.textContent = JSON.stringify(definition.definition, null, 2);
  els.copyJsonButton.disabled = false;
}

function relationItem(row, mode) {
  const wrapper = document.createElement("div");
  wrapper.className = "relation-item";
  const target = mode === "references" ? row.target : row.source;
  const name = document.createElement("strong");
  name.textContent = target.name || "(unnamed definition)";
  const meta = document.createElement("div");
  meta.className = "result-type";
  meta.textContent = `${target.entity_type || "Unresolved"} / ${target.hash_unsigned}`;
  const path = document.createElement("div");
  path.className = "result-desc";
  path.textContent = `${row.field_name} at ${row.json_path}`;
  wrapper.append(name, meta, path);

  if (target.entity_type && target.hash_unsigned != null) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Open definition";
    button.addEventListener("click", () => loadDefinition(target.entity_type, target.hash_unsigned));
    wrapper.appendChild(button);
  }

  return wrapper;
}

async function loadRelations(mode) {
  const selected = state.selected;
  const panel = mode === "references" ? els.referencesPanel : els.referencedByPanel;
  clear(panel);
  if (!selected) {
    panel.appendChild(emptyMessage("Select a definition first."));
    return;
  }
  panel.appendChild(emptyMessage("Loading relationships..."));
  try {
    const data = await fetchJson(
      `/definitions/${encodeURIComponent(selected.entity_type)}/${selected.hash_unsigned}/${mode}?limit=50`
    );
    clear(panel);
    const rows = data.references || [];
    if (!rows.length) {
      panel.appendChild(emptyMessage("No relationships found for this direction."));
      return;
    }
    const list = document.createElement("div");
    list.className = "relation-list";
    for (const row of rows) {
      list.appendChild(relationItem(row, mode));
    }
    panel.appendChild(list);
  } catch (error) {
    clear(panel);
    panel.appendChild(errorMessage(`Relationship lookup failed: ${error.message}`));
  }
}

async function loadDefinition(entityType, hash) {
  try {
    const definition = await fetchJson(`/definitions/${encodeURIComponent(entityType)}/${hash}`);
    renderDetail(definition);
    await Promise.all([loadRelations("references"), loadRelations("referenced-by")]);
    activateResult(entityType, hash);
  } catch (error) {
    els.detailDescription.textContent = `Definition lookup failed: ${error.message}`;
  }
}

function activateResult(entityType, hash) {
  for (const item of els.resultList.querySelectorAll(".result-item")) {
    item.classList.toggle("active", item.dataset.entityType === entityType && item.dataset.hash === String(hash));
  }
}

function setTab(name) {
  state.activeTab = name;
  for (const tab of document.querySelectorAll(".tab")) {
    tab.classList.toggle("active", tab.dataset.tab === name);
  }
  els.referencesPanel.classList.toggle("hidden", name !== "references");
  els.referencedByPanel.classList.toggle("hidden", name !== "referenced-by");
  els.jsonPanel.classList.toggle("hidden", name !== "json");
}

function bindEvents() {
  els.searchForm.addEventListener("submit", (event) => {
    event.preventDefault();
    state.query = els.queryInput.value.trim();
    state.type = els.typeSelect.value;
    state.offset = 0;
    search();
  });

  els.prevButton.addEventListener("click", () => {
    state.offset = Math.max(0, state.offset - state.limit);
    search();
  });

  els.nextButton.addEventListener("click", () => {
    state.offset += state.limit;
    search();
  });

  els.copyJsonButton.addEventListener("click", async () => {
    if (!state.selectedJson) return;
    await navigator.clipboard.writeText(JSON.stringify(state.selectedJson, null, 2));
    els.copyJsonButton.textContent = "Copied";
    setTimeout(() => {
      els.copyJsonButton.textContent = "Copy JSON";
    }, 1200);
  });

  for (const tab of document.querySelectorAll(".tab")) {
    tab.addEventListener("click", () => setTab(tab.dataset.tab));
  }
}

async function init() {
  bindEvents();
  els.queryInput.value = state.query;
  try {
    const stats = await fetchJson("/stats");
    renderStats(stats);
    await search();
  } catch (error) {
    els.snapshotLine.textContent = `API unavailable: ${error.message}`;
    clear(els.resultList);
    els.resultList.appendChild(errorMessage("The catalogue API is not ready."));
  }
}

init();
