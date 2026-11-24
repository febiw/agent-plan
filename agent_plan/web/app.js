"use strict";

const $ = (selector) => document.querySelector(selector);
const STATUS_LABELS = { pending: "To do", in_progress: "In progress", blocked: "Blocked", done: "Done" };
const VIEW_TITLES = { "": "All work items", ready: "Ready to start", in_progress: "In progress", blocked: "Blocked work", done: "Completed work", pending: "To do" };
let items = [];
let selectedId = null;
let refreshPromise = null;
let selectionRequest = 0;
let collapsed = null;
let mode = "hierarchy";
let initialSelection = false;
let phaseOptionsKey = "";
let project = null;
let view = "browser";

function showView(nextView) {
  view = nextView;
  $("#workspace").hidden = view !== "browser";
  $("#board-view").hidden = view !== "board";
  for (const button of document.querySelectorAll("[data-view]")) {
    const active = button.dataset.view === view;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  }
}

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content !== undefined) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function report(error) {
  $("#error").textContent = error.message;
  $("#error").hidden = false;
}

async function api(path, method = "GET", data) {
  const options = { method };
  if (data !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(data);
  }
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
  return payload;
}

function itemPath(id) {
  return `/api/items/${encodeURIComponent(id)}`;
}

function typeIcon(type) {
  const icon = element("span", type[0].toUpperCase(), `type-icon ${type}`);
  icon.title = type;
  icon.setAttribute("aria-label", type);
  return icon;
}

function statusBadge(status) {
  return element("span", STATUS_LABELS[status], `badge ${status}`);
}

function renderPhaseOptions() {
  const phases = items.filter((item) => item.type === "phase");
  const key = JSON.stringify(phases.map((item) => [item.id, item.title]));
  if (key === phaseOptionsKey) return;
  phaseOptionsKey = key;
  const select = $("#phase-filter");
  const selected = select.value;
  const all = element("option", "All phases");
  all.value = "";
  select.replaceChildren(all);
  for (const phase of phases) {
    const option = element("option", phase.title);
    option.value = phase.id;
    select.append(option);
  }
  if (phases.some((phase) => phase.id === selected)) select.value = selected;
}

function renderTree() {
  renderPhaseOptions();
  if (collapsed === null) collapsed = new Set(items.filter((item) => item.type === "epic" || item.type === "feature").map((item) => item.id));
  const query = $("#search").value.toLowerCase().trim();
  const status = $("#filter").value;
  const phase = $("#phase-filter").value;
  const type = $("#type-filter").value;
  const byId = new Map(items.map((item) => [item.id, item]));
  const order = $("#sort-order").value;
  const ordered = [...items].sort((a, b) => {
    if (order === "title") return a.title.localeCompare(b.title) || a.id.localeCompare(b.id);
    if (order === "updated") return b.updated_at.localeCompare(a.updated_at) || a.id.localeCompare(b.id);
    return a.created_at.localeCompare(b.created_at) || a.id.localeCompare(b.id);
  });
  function phaseId(item) {
    while (item.parent_id) item = byId.get(item.parent_id);
    return item.id;
  }
  const matches = new Set(ordered.filter((item) =>
    `${item.id} ${item.title} ${item.description}`.toLowerCase().includes(query) &&
    (!status || (status === "ready" ? item.ready : item.status === status)) &&
    (!phase || phaseId(item) === phase) && (!type || item.type === type)
  ).map((item) => item.id));
  renderBoard(ordered.filter((item) => matches.has(item.id)), byId);
  const visible = new Set(matches);
  for (const id of matches) {
    let parent = byId.get(id).parent_id;
    while (parent) {
      visible.add(parent);
      parent = byId.get(parent).parent_id;
    }
  }
  const forceOpen = Boolean(query || status || type);
  function row(item, expandable) {
    const entry = element("div", undefined, `work-entry${selectedId === item.id ? " selected" : ""}${matches.has(item.id) ? "" : " context-row"}`);
    if (expandable) {
      const toggle = element("button", undefined, "tree-toggle");
      const expanded = forceOpen || !collapsed.has(item.id);
      toggle.setAttribute("aria-expanded", String(expanded));
      toggle.setAttribute("aria-label", `${expanded ? "Collapse" : "Expand"} ${item.id}`);
      toggle.append(element("span", undefined, "chevron"));
      toggle.disabled = forceOpen;
      toggle.onclick = () => {
        if (collapsed.has(item.id)) collapsed.delete(item.id);
        else collapsed.add(item.id);
        renderTree();
      };
      entry.append(toggle);
    } else if (mode === "hierarchy") {
      entry.append(element("span", undefined, "toggle-spacer"));
    }
    const button = element("button", undefined, "work-row");
    button.dataset.itemId = item.id;
    button.setAttribute("aria-pressed", String(selectedId === item.id));
    button.title = `${item.type}: ${item.title}`;
    const heading = element("span", undefined, "row-heading");
    heading.append(typeIcon(item.type), element("span", item.id, "row-key"));
    const badges = element("span", undefined, "row-badges");
    badges.append(statusBadge(item.status));
    if (item.ready) badges.append(element("span", "Ready", "badge ready"));
    heading.append(badges);
    button.append(heading, element("span", item.title, "row-title"));
    if (item.blocked_by.length) {
      const blocker = element("span", `Waiting on ${item.blocked_by.length} prerequisite${item.blocked_by.length === 1 ? "" : "s"}`, "row-blocker");
      blocker.title = item.blocked_by.join(", ");
      button.append(blocker);
    }
    button.onclick = () => selectItem(item.id).catch(report);
    entry.append(button);
    return entry;
  }
  function level(parent) {
    const group = element("div", undefined, parent ? "tree-level" : "");
    for (const item of ordered.filter((entry) => entry.parent_id === parent && visible.has(entry.id))) {
      const children = items.some((entry) => entry.parent_id === item.id && visible.has(entry.id));
      group.append(row(item, children));
      if (children && (forceOpen || !collapsed.has(item.id))) group.append(level(item.id));
    }
    return group;
  }
  const tree = $("#tree");
  tree.replaceChildren();
  if (mode === "hierarchy") tree.append(level(null));
  else for (const item of ordered.filter((entry) => matches.has(entry.id))) tree.append(row(item, false));
  if (!matches.size) tree.append(element("p", items.length ? "No matching work items. Try changing the filters." : "No work items yet. Create a phase to start.", "empty-state"));
  $("#summary").textContent = `${items.length} work items / ${items.filter((item) => item.status === "done").length} done`;
  $("#result-count").textContent = `${matches.size} result${matches.size === 1 ? "" : "s"}${mode === "hierarchy" && (query || status || type) ? " + parent context" : ""}`;
  $("#nav-items").textContent = items.length;
  $("#view-title").textContent = VIEW_TITLES[status];
  $("#hierarchy-actions").hidden = mode !== "hierarchy";
  $("#expand-all").disabled = forceOpen;
  $("#collapse-all").disabled = forceOpen;
  for (const nav of document.querySelectorAll("[data-status]")) {
    const active = nav.dataset.status === status;
    nav.classList.toggle("active", active);
    if (active) nav.setAttribute("aria-current", "page");
    else nav.removeAttribute("aria-current");
  }
  for (const control of document.querySelectorAll("[data-mode]")) {
    control.classList.toggle("active", control.dataset.mode === mode);
    control.setAttribute("aria-pressed", String(control.dataset.mode === mode));
  }
}

function renderBoard(matchingItems, byId) {
  const board = $("#board");
  board.replaceChildren();
  for (const [status, label] of Object.entries(STATUS_LABELS)) {
    const column = element("section", undefined, "board-column");
    column.dataset.status = status;
    column.setAttribute("aria-label", label);
    const entries = matchingItems.filter((item) => item.status === status);
    const heading = element("div", undefined, "board-column-heading");
    heading.append(element("h2", label), element("span", String(entries.length), "column-count"));
    column.append(heading);
    for (const item of entries) {
      const card = element("button", undefined, `board-card${selectedId === item.id ? " selected" : ""}`);
      card.dataset.itemId = item.id;
      card.append(element("span", item.title, "card-title"));
      if (item.parent_id) card.append(element("span", byId.get(item.parent_id).title, "card-parent"));
      const footer = element("span", undefined, "card-footer");
      footer.append(typeIcon(item.type), element("span", item.id));
      if (item.ready) footer.append(element("span", "Ready", "badge ready"));
      card.append(footer);
      if (item.blocked_by.length) card.append(element("span", `Waiting on ${item.blocked_by.length} prerequisite${item.blocked_by.length === 1 ? "" : "s"}`, "card-blocker"));
      card.onclick = () => selectItem(item.id).catch(report);
      column.append(card);
    }
    if (!entries.length) column.append(element("p", "No matching work items", "empty-state"));
    board.append(column);
  }
}

async function refresh(reloadDetail = false) {
  if (refreshPromise) {
    await refreshPromise;
    if (reloadDetail) return refresh(true);
    return;
  }
  refreshPromise = (async () => {
    const [itemData, projectData] = await Promise.all([api("/api/items"), api("/api/project")]);
    items = itemData.items;
    project = projectData;
    $("#project-key").textContent = project.key;
    $("#project-kind").textContent = project.is_demo ? "Simulated demo project" : "Software project";
    $("#demo-banner").hidden = !project.is_demo;
    renderTree();
    if (!initialSelection && items.length) {
      initialSelection = true;
      await selectItem(location.hash ? decodeURIComponent(location.hash.slice(1)) : items[0].id, false, false);
    } else if (reloadDetail && selectedId) {
      await selectItem(selectedId, false, false);
    }
    if (reloadDetail) $("#error").hidden = true;
  })();
  try {
    await refreshPromise;
  } finally {
    refreshPromise = null;
  }
}

function linkedItem(id, label = id) {
  const link = element("a", label, "link-button");
  link.href = `#${encodeURIComponent(id)}`;
  link.onclick = (event) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    selectItem(id).catch(report);
  };
  return link;
}

async function selectItem(id, updateHistory = true, openBrowser = true) {
  const request = ++selectionRequest;
  const item = await api(itemPath(id));
  if (request !== selectionRequest) return;
  if (updateHistory && location.hash !== `#${encodeURIComponent(id)}`) {
    history.pushState(null, "", `#${encodeURIComponent(id)}`);
  } else if (!location.hash) {
    history.replaceState(null, "", `#${encodeURIComponent(id)}`);
  }
  selectedId = id;
  if (openBrowser) showView("browser");
  const byId = new Map(items.map((entry) => [entry.id, entry]));
  let parent = item.parent_id;
  while (parent && byId.has(parent)) {
    collapsed.delete(parent);
    parent = byId.get(parent).parent_id;
  }
  renderTree();
  renderDetail(item);
  $("#detail").scrollTop = 0;
}

function propertyList(entries) {
  const list = element("dl", undefined, "property-list");
  for (const [label, value] of entries) {
    list.append(element("dt", label));
    const definition = element("dd");
    if (typeof value === "string") definition.textContent = value;
    else definition.append(value);
    list.append(definition);
  }
  return list;
}

function renderDetail(item) {
  const panel = $("#detail");
  const byId = new Map(items.map((entry) => [entry.id, entry]));
  const topline = element("div", undefined, "detail-topline");
  const breadcrumb = element("nav", undefined, "issue-breadcrumb");
  breadcrumb.setAttribute("aria-label", "Work item ancestry");
  const ancestors = [];
  let parent = item.parent_id;
  while (parent) {
    const ancestor = byId.get(parent);
    ancestors.unshift(ancestor);
    parent = ancestor.parent_id;
  }
  for (const ancestor of ancestors) {
    const link = linkedItem(ancestor.id, ancestor.title);
    link.title = `${ancestor.type}: ${ancestor.id}`;
    const separator = element("span", "/", "breadcrumb-separator");
    separator.setAttribute("aria-hidden", "true");
    breadcrumb.append(link, separator);
  }
  const current = element("span", item.id, "current-issue");
  current.setAttribute("aria-current", "page");
  breadcrumb.append(current);
  topline.append(typeIcon(item.type), breadcrumb);
  const close = element("button", "x", "icon-button");
  close.setAttribute("aria-label", "Close work item details");
  close.onclick = () => {
    selectionRequest += 1;
    selectedId = null;
    panel.replaceChildren(element("div", "Select a work item to view its details.", "detail-empty"));
    renderTree();
  };
  topline.append(close);
  panel.replaceChildren(topline, element("h2", item.title));
  const statusForm = element("form", undefined, "status-form");
  const statusLabel = element("label", "Status");
  const status = element("select");
  for (const [value, label] of Object.entries(STATUS_LABELS)) {
    const option = element("option", label);
    option.value = value;
    option.selected = item.status === value;
    status.append(option);
  }
  statusLabel.append(status);
  const actorLabel = element("label", "Actor");
  const actor = element("input");
  actor.value = "human";
  actor.required = true;
  actorLabel.append(actor);
  const save = element("button", "Update status", "secondary");
  save.type = "submit";
  const commentShortcut = element("button", "Comment", "secondary");
  commentShortcut.type = "button";
  statusForm.append(statusLabel, actorLabel, save, commentShortcut);
  statusForm.onsubmit = async (event) => {
    event.preventDefault();
    save.disabled = true;
    try {
      await api(itemPath(item.id), "PATCH", { status: status.value, actor: actor.value, revision: item.revision });
      await refresh(true);
    } catch (error) { report(error); } finally { save.disabled = false; }
  };
  panel.append(statusForm);
  const layout = element("div", undefined, "detail-layout");
  const content = element("div", undefined, "detail-main");
  const properties = element("div", undefined, "detail-properties");
  properties.append(element("h3", "Details"), propertyList([
    ["Type", item.type[0].toUpperCase() + item.type.slice(1)],
    ["Status", statusBadge(item.status)],
    ["Parent", item.parent_id ? linkedItem(item.parent_id) : "Top-level milestone"],
    ["Revision", String(item.revision)],
  ]));
  properties.append(element("h3", "Progress"));
  const progress = element("progress");
  progress.max = item.progress.total;
  progress.value = item.progress.done;
  progress.setAttribute("aria-label", `${item.progress.done} of ${item.progress.total} leaf items complete`);
  properties.append(progress, element("p", `${item.progress.done} of ${item.progress.total} leaf items complete`, "metadata"));
  if (item.type !== "task") properties.append(element("p", "Parent closure is explicit, not automatic.", "metadata"));
  properties.append(element("h3", "Dates"), propertyList([
    ["Created", new Date(item.created_at).toLocaleString()],
    ["Updated", new Date(item.updated_at).toLocaleString()],
  ]));
  content.append(element("h3", "Description"), element("p", item.description || "No description yet.", "description"));
  content.append(element("h3", "Acceptance criteria"));
  const criteria = element("ul");
  for (const criterion of item.acceptance_criteria) criteria.append(element("li", criterion));
  content.append(criteria.childNodes.length ? criteria : element("p", "Not yet defined.", "metadata"));
  content.append(element("h3", "Dependencies"));
  const dependencies = element("div", undefined, "child-links");
  for (const id of item.dependencies) dependencies.append(linkedItem(id));
  content.append(item.dependencies.length ? dependencies : element("p", "No direct dependencies.", "metadata"));
  if (item.blocked_by.length) content.append(element("p", `Unfinished prerequisites (including parent prerequisites): ${item.blocked_by.join(", ")}`, "dependency-note"));
  if (item.children.length) {
    const childrenSection = element("section", undefined, "child-items");
    childrenSection.setAttribute("aria-label", "Child work items");
    childrenSection.append(element("h3", "Child work items"));
    const children = element("ul", undefined, "child-item-list");
    for (const id of item.children) {
      const child = byId.get(id);
      const row = element("li", undefined, "child-item-row");
      const link = linkedItem(id);
      link.append(element("span", child.title, "child-item-title"));
      row.append(typeIcon(child.type), link, statusBadge(child.status));
      children.append(row);
    }
    childrenSection.append(children);
    content.append(childrenSection);
  }
  content.append(element("h3", "Activity"));
  const tabs = element("div", undefined, "activity-tabs");
  const commentsTab = element("button", "Comments", "active");
  const historyTab = element("button", "History");
  const commentsPanel = element("section", undefined, "comments-panel");
  const historyPanel = element("section", undefined, "history-panel");
  commentsPanel.setAttribute("aria-label", "Comments");
  historyPanel.setAttribute("aria-label", "History");
  historyPanel.hidden = true;
  function activityTab(showComments) {
    commentsPanel.hidden = !showComments;
    historyPanel.hidden = showComments;
    commentsTab.classList.toggle("active", showComments);
    historyTab.classList.toggle("active", !showComments);
    commentsTab.setAttribute("aria-pressed", String(showComments));
    historyTab.setAttribute("aria-pressed", String(!showComments));
  }
  commentsTab.setAttribute("aria-pressed", "true");
  historyTab.setAttribute("aria-pressed", "false");
  commentsTab.onclick = () => activityTab(true);
  historyTab.onclick = () => activityTab(false);
  tabs.append(commentsTab, historyTab);
  if (!item.comments.length) commentsPanel.append(element("p", "No comments yet. Add a progress note or decision.", "metadata"));
  for (const comment of item.comments) {
    const node = element("div", undefined, "comment");
    const avatar = element("span", comment.actor.slice(0, 2).toUpperCase(), "avatar");
    avatar.setAttribute("aria-hidden", "true");
    const contents = element("div", undefined, "comment-content");
    contents.append(element("p", `${comment.actor} / ${new Date(comment.at).toLocaleString()}`, "metadata"));
    contents.append(element("p", comment.body, "comment-body"));
    node.append(avatar, contents);
    commentsPanel.append(node);
  }
  const commentForm = element("form", undefined, "comment-form");
  const commentLabel = element("label", "Progress note, decision or evidence");
  const body = element("textarea");
  body.required = true;
  body.rows = 3;
  commentLabel.append(body);
  const submit = element("button", "Add comment");
  submit.type = "submit";
  commentForm.append(commentLabel, submit);
  commentForm.onsubmit = async (event) => {
    event.preventDefault();
    submit.disabled = true;
    try {
      await api(itemPath(item.id) + "/comments", "POST", { body: body.value, actor: actor.value, revision: item.revision });
      await refresh(true);
    } catch (error) { report(error); } finally { submit.disabled = false; }
  };
  commentShortcut.onclick = () => {
    activityTab(true);
    body.scrollIntoView({ behavior: "smooth", block: "center" });
    body.focus({ preventScroll: true });
  };
  commentsPanel.append(commentForm);
  for (const event of [...item.history].reverse()) {
    const node = element("details", undefined, "event");
    const label = event.action === "created" ? "Created work item" : event.action === "commented" ? "Added a comment" : event.changes.status ? `Status: ${STATUS_LABELS[event.changes.status.from]} to ${STATUS_LABELS[event.changes.status.to]}` : "Updated details";
    node.append(element("summary", `${label} / ${event.actor} / r${event.revision}`));
    node.append(element("p", new Date(event.at).toLocaleString(), "metadata"));
    node.append(element("pre", JSON.stringify(event.changes, null, 2)));
    historyPanel.append(node);
  }
  content.append(tabs, commentsPanel, historyPanel);
  layout.append(content, properties);
  panel.append(layout);
}

function parentOptions() {
  const types = { epic: "phase", feature: "epic", task: "feature" };
  const type = $("#create-type").value;
  const parent = $("#create-parent");
  parent.replaceChildren();
  parent.disabled = type === "phase";
  parent.required = type !== "phase";
  if (type === "phase") parent.append(element("option", "No parent"));
  else {
    const placeholder = element("option", "Choose a parent");
    placeholder.value = "";
    parent.append(placeholder);
    for (const item of items.filter((entry) => entry.type === types[type])) {
      const option = element("option", `${item.id}: ${item.title}`);
      option.value = item.id;
      parent.append(option);
    }
  }
}

$("#search").oninput = renderTree;
$("#filter").onchange = renderTree;
$("#phase-filter").onchange = renderTree;
$("#type-filter").onchange = renderTree;
$("#sort-order").onchange = renderTree;
$("#refresh").onclick = () => refresh(true).catch(report);
for (const button of document.querySelectorAll("[data-view]")) {
  button.onclick = () => showView(button.dataset.view);
}
window.addEventListener("popstate", () => {
  if (location.hash) selectItem(decodeURIComponent(location.hash.slice(1)), false).catch(report);
});
for (const nav of document.querySelectorAll("[data-status]")) {
  nav.onclick = () => {
    $("#filter").value = nav.dataset.status;
    renderTree();
  };
}
for (const control of document.querySelectorAll("[data-mode]")) {
  control.onclick = () => {
    mode = control.dataset.mode;
    renderTree();
  };
}
$("#expand-all").onclick = () => { collapsed.clear(); renderTree(); };
$("#collapse-all").onclick = () => {
  collapsed = new Set(items.filter((item) => item.type !== "task").map((item) => item.id));
  renderTree();
};
function openCreate() {
  $("#create-error").textContent = "";
  $("#create-id-hint").textContent = project
    ? `An ID such as ${project.key}-${project.next_number} will be assigned automatically on creation.`
    : "The project assigns an ID automatically when you create the item.";
  parentOptions();
  $("#create-dialog").showModal();
}
$("#new-item").onclick = openCreate;
$("#list-create").onclick = openCreate;
$("#create-type").onchange = parentOptions;
$("#cancel-create").onclick = () => $("#create-dialog").close();
$("#create-form").onsubmit = async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = Object.fromEntries(new FormData(form));
  data.parent_id = data.type === "phase" ? null : data.parent_id;
  data.dependencies = data.dependencies.split(",").map((id) => id.trim()).filter(Boolean);
  data.acceptance_criteria = data.acceptance_criteria.split("\n").map((line) => line.trim()).filter(Boolean);
  const submit = form.querySelector('[type="submit"]');
  submit.disabled = true;
  try {
    const item = await api("/api/items", "POST", data);
    $("#create-dialog").close();
    form.reset();
    // A new item must be visible even when it doesn't match the previous filters.
    for (const selector of ["#search", "#filter", "#phase-filter", "#type-filter"]) $(selector).value = "";
    await refresh();
    await selectItem(item.id);
    $("#error").hidden = true;
  } catch (error) {
    $("#create-error").textContent = error.message;
  } finally { submit.disabled = false; }
};

refresh().catch(report);
// Poll only the list, preserving unsaved detail forms and their revision checks.
setInterval(() => refresh().catch(report), 5000);
