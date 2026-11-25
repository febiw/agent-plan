"use strict";

const $ = (selector) => document.querySelector(selector);
const STATUS = { pending: "To do", in_progress: "In progress", blocked: "Blocked", done: "Done" };
const TYPE = { phase: "Phase", epic: "Epic", feature: "Feature", task: "Task" };
const CHILD_TYPE = { phase: "epic", epic: "feature", feature: "task" };
const PARENT_TYPE = { epic: "phase", feature: "epic", task: "feature" };
const VIEWS = {
  plan: ["Plan", "A living view of the work, from phases down to tasks."],
  board: ["Board", "What is waiting, moving, stuck and finished."],
  activity: ["Activity", "Recent progress and notes."],
};
const FILTERS = {
  all: () => true,
  active: (item) => item.status === "in_progress",
  ready: (item) => item.ready && !item.children.length,
  blocked: (item) => item.status === "blocked",
  done: (item) => item.status === "done",
};
const NAME_KEY = "agent-plan.name";
const SVG_NS = "http://www.w3.org/2000/svg";
const ICONS = {
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.5 20c.6-3.6 3.6-5.5 7.5-5.5s6.9 1.9 7.5 5.5",
  chevron: "M9 6l6 6-6 6",
  phase: "M6 21V4M6 4h11l-2.5 4L17 12H6",
  epic: "M12 3l9 5-9 5-9-5zM3 13l9 5 9-5",
  feature: "M12 3l2.7 5.8 6.3.7-4.7 4.3 1.3 6.2-5.6-3.1-5.6 3.1 1.3-6.2L3 9.5l6.3-.7z",
  task: "M5 12.5l4.5 4.5L19 7.5",
  comment: "M4 5h16v11H9l-5 4z",
  check: "M5 12.5l4.5 4.5L19 7.5",
  minus: "M7 12h10",
  close: "M6 6l12 12M18 6L6 18",
};

const state = { view: "plan", filter: "all", query: "", level: "feature", phase: "", selected: null, open: null, error: "" };
const drafts = new Map();
let items = [];
let byId = new Map();
let project = null;
let snapshot = "";
let loaded = false;
let queue = Promise.resolve();

/* ---------- helpers ---------- */

function el(tag, content, className) {
  const node = document.createElement(tag);
  if (content !== undefined) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function icon(name) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(SVG_NS, "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

function button(label, className, onclick) {
  const node = el("button", label, className);
  node.type = "button";
  node.onclick = onclick;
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

const itemPath = (id) => `/api/items/${encodeURIComponent(id)}`;
const percent = (item) => Math.round((100 * item.progress.done) / item.progress.total);
const fmtDate = (iso) => new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });

function ago(iso) {
  const seconds = Math.max(0, (Date.now() - Date.parse(iso)) / 1000);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  if (seconds < 7 * 86400) return `${Math.floor(seconds / 86400)}d ago`;
  return fmtDate(iso);
}

function dayLabel(iso) {
  const date = new Date(iso);
  const today = new Date();
  const yesterday = new Date(today.getTime() - 86400000);
  if (date.toDateString() === today.toDateString()) return "Today";
  if (date.toDateString() === yesterday.toDateString()) return "Yesterday";
  return date.toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" });
}

function ancestors(item) {
  const trail = [];
  for (let parent = byId.get(item.parent_id); parent; parent = byId.get(parent.parent_id)) trail.unshift(parent);
  return trail;
}

function doneAt(item) {
  for (const event of [...item.history].reverse()) {
    if (event.changes.status && event.changes.status.to === "done") return event.at;
  }
  return item.updated_at;
}

const textMatch = (item) => !state.query || `${item.id} ${item.title} ${item.description}`.toLowerCase().includes(state.query);

/* ---------- small building blocks ---------- */

function pill(status) {
  return el("span", STATUS[status], `pill ${status}`);
}

function stateDot(status) {
  const dot = el("span", undefined, `state ${status}`);
  if (status === "done") dot.append(icon("check"));
  if (status === "blocked") dot.append(icon("minus"));
  dot.title = STATUS[status];
  return dot;
}

function tile(type) {
  const node = el("span", undefined, `tile ${type}`);
  node.append(icon(type));
  node.title = TYPE[type];
  return node;
}

function bar(value) {
  const track = el("span", undefined, `bar${value === 100 ? " full" : ""}`);
  const fill = el("span", undefined, "fill");
  fill.style.width = `${value}%`;
  track.append(fill);
  track.setAttribute("aria-hidden", "true");
  return track;
}

// Only name a wait the item introduces itself; inherited waits are implied by its parent.
function hint(item, leafOnly = true) {
  if (item.status === "done") return null;
  const parent = byId.get(item.parent_id);
  const inherited = new Set(parent ? parent.blocked_by : []);
  const own = item.blocked_by.filter((id) => !inherited.has(id));
  if (own.length) {
    const names = own.map((id) => byId.get(id).title);
    const tag = el("span", own.length === 1 ? `Waiting on ${names[0]}` : `Waiting on ${own.length} items`, "tag waiting");
    tag.title = names.join("\n");
    return tag;
  }
  if (item.ready && (!leafOnly || !item.children.length)) return el("span", "Up next", "tag next");
  return null;
}

function itemLink(item, label = item.title) {
  const link = button(label, "item-link", () => select(item.id));
  link.title = `${TYPE[item.type]} ${item.id}`;
  return link;
}

/* ---------- plan view ---------- */

function renderPlan(root) {
  const filtering = state.filter !== "all" || Boolean(state.query);
  const hits = new Set(items.filter((item) => FILTERS[state.filter](item) && textMatch(item)).map((item) => item.id));
  const visible = new Set(hits);
  for (const id of hits) for (const parent of ancestors(byId.get(id))) visible.add(parent.id);

  function row(item) {
    const kids = item.children.map((id) => byId.get(id)).filter((child) => visible.has(child.id));
    const open = kids.length > 0 && (filtering || state.open.has(item.id));
    const wrap = el("div", undefined, `node ${item.type}${hits.has(item.id) ? "" : " context"}${item.id === state.selected ? " selected" : ""}`);
    const head = el("div", undefined, "node-head");
    if (kids.length) {
      const toggle = button(undefined, "toggle", () => {
        if (state.open.has(item.id)) state.open.delete(item.id);
        else state.open.add(item.id);
        renderMain();
      });
      toggle.append(icon("chevron"));
      toggle.setAttribute("aria-expanded", String(open));
      toggle.setAttribute("aria-label", `${open ? "Collapse" : "Expand"} ${item.title}`);
      toggle.disabled = filtering;
      head.append(toggle);
    } else if (item.type !== "task") {
      head.append(el("span", undefined, "toggle-spacer"));
    }
    head.append(planButton(item));
    wrap.append(head);
    if (open) {
      const box = el("div", undefined, "children");
      for (const child of kids) box.append(row(child));
      wrap.append(box);
    }
    return wrap;
  }

  const tree = el("div", undefined, "tree");
  for (const item of items.filter((entry) => !entry.parent_id && visible.has(entry.id))) tree.append(row(item));
  if (!visible.size) {
    tree.append(empty(items.length ? "Nothing matches. Try a different filter or search." : "No plan yet. Create a phase to get started."));
  }
  root.append(tree);
}

function planButton(item) {
  const node = button(undefined, "node-main", () => select(item.id));
  if (item.id === state.selected) node.setAttribute("aria-current", "true");
  const text = el("span", undefined, "node-text");
  text.append(el("span", item.title, "node-title"));
  if (item.type !== "task" && item.description) text.append(el("span", item.description, "node-desc"));
  const meta = el("span", undefined, "node-meta");
  const note = hint(item);
  if (note) meta.append(note);
  meta.append(pill(item.status));
  if (item.children.length) meta.append(bar(percent(item)), el("span", `${percent(item)}%`, "pct"));
  else meta.append(el("span", item.status === "done" ? fmtDate(doneAt(item)) : "", "when"));
  node.append(item.type === "task" ? stateDot(item.status) : tile(item.type), text, meta);
  return node;
}

/* ---------- board view ---------- */

function renderBoard(root) {
  const phases = items.filter((item) => !item.parent_id);
  const select = $("#board-phase");
  const wanted = JSON.stringify(phases.map((phase) => [phase.id, phase.title]));
  if (select.dataset.options !== wanted) {
    select.dataset.options = wanted;
    select.replaceChildren(new Option("All phases", ""), ...phases.map((phase) => new Option(phase.title, phase.id)));
  }
  select.value = phases.some((phase) => phase.id === state.phase) ? state.phase : "";
  state.phase = select.value;

  const cards = items.filter((item) =>
    item.type === state.level && textMatch(item) && (!state.phase || (ancestors(item)[0] || item).id === state.phase));
  const board = el("div", undefined, "board");
  for (const status of Object.keys(STATUS)) {
    const column = el("section", undefined, `column ${status}`);
    const list = cards.filter((item) => item.status === status);
    const head = el("div", undefined, "column-head");
    head.append(stateDot(status), el("h2", STATUS[status]), el("span", String(list.length), "count"));
    column.append(head);
    for (const item of list) column.append(boardCard(item));
    if (!list.length) column.append(el("p", "Nothing here", "column-empty"));
    board.append(column);
  }
  root.append(board);
}

function boardCard(item) {
  const card = button(undefined, `card${item.id === state.selected ? " selected" : ""}`, () => select(item.id));
  const parent = byId.get(item.parent_id);
  if (parent) card.append(el("span", parent.title, "card-trail"));
  card.append(el("span", item.title, "card-title"));
  const foot = el("span", undefined, "card-foot");
  if (item.children.length) {
    const progress = el("span", undefined, "card-progress");
    progress.append(bar(percent(item)), el("span", `${item.progress.done}/${item.progress.total}`, "pct"));
    foot.append(progress);
  }
  const note = hint(item, false);
  if (note) foot.append(note);
  if (foot.childNodes.length) card.append(foot);
  return card;
}

/* ---------- activity view ---------- */

function statusVerb(from, to) {
  if (to === "done") return "Completed";
  if (to === "in_progress") return "Started";
  if (to === "blocked") return "Blocked";
  return from === "done" ? "Reopened" : "Moved back to To do";
}

function renderActivity(root) {
  const entries = [];
  for (const item of items.filter(textMatch)) {
    for (const event of item.history) {
      if (event.action === "commented" || (event.action === "updated" && event.changes.status)) entries.push({ item, event });
    }
  }
  entries.sort((a, b) => b.event.at.localeCompare(a.event.at));
  const feed = el("div", undefined, "feed");
  let day = "";
  for (const { item, event } of entries.slice(0, 100)) {
    const label = dayLabel(event.at);
    if (label !== day) {
      day = label;
      feed.append(el("h2", label, "day"));
    }
    const entry = el("div", undefined, "feed-item");
    const comment = event.action === "commented";
    const lead = comment ? el("span", undefined, "bubble") : stateDot(event.changes.status.to);
    if (comment) lead.append(icon("comment"));
    const body = el("div", undefined, "feed-body");
    const what = comment ? "Note" : statusVerb(event.changes.status.from, event.changes.status.to);
    body.append(itemLink(item), el("span", `${what} · ${event.actor} · ${ago(event.at)}`, "feed-meta"));
    if (comment) body.append(el("p", event.changes.comment.to.body, "quote"));
    entry.append(lead, body);
    feed.append(entry);
  }
  if (!entries.length) feed.append(empty("No activity yet. Status changes and notes will appear here."));
  root.append(feed);
}

function empty(message) {
  return el("p", message, "empty");
}

/* ---------- detail drawer ---------- */

function block(title, ...nodes) {
  const section = el("section", undefined, "block");
  section.append(el("h3", title), ...nodes);
  return section;
}

function renderDrawer() {
  const drawer = $("#drawer");
  const item = byId.get(state.selected);
  document.body.classList.toggle("drawer-open", Boolean(item));
  drawer.hidden = !item;
  if (!item) {
    drawer.replaceChildren();
    delete drawer.dataset.id;
    return;
  }
  const scrollTop = drawer.dataset.id === item.id ? drawer.scrollTop : 0;
  drawer.dataset.id = item.id;

  const top = el("div", undefined, "drawer-top");
  const kind = el("span", undefined, `kind ${item.type}`);
  kind.append(icon(item.type), TYPE[item.type]);
  const close = button(undefined, "icon-button", () => select(null));
  close.append(icon("close"));
  close.setAttribute("aria-label", "Close details");
  top.append(kind, el("span", item.id, "muted"), close);

  const trail = el("nav", undefined, "trail");
  trail.setAttribute("aria-label", "Where this fits");
  ancestors(item).forEach((parent, index) => {
    if (index) trail.append(el("span", "›", "sep"));
    trail.append(itemLink(parent));
  });

  const picker = el("select", undefined, `status-select ${item.status}`);
  picker.setAttribute("aria-label", "Status");
  for (const [value, label] of Object.entries(STATUS)) picker.append(new Option(label, value));
  picker.value = item.status;
  picker.onchange = async () => {
    const status = picker.value;
    const actor = await who();
    if (!actor) {
      picker.value = item.status;
      return;
    }
    act(() => api(itemPath(item.id), "PATCH", { status, actor, revision: byId.get(item.id).revision }));
  };
  const summary = el("div", undefined, "summary");
  summary.append(picker);
  if (item.children.length) {
    summary.append(bar(percent(item)), el("span", `${item.progress.done} of ${item.progress.total} tasks done`, "muted"));
  }

  const sections = [
    block("About", el("p", item.description || "No description yet.", item.description ? "about" : "about muted")),
  ];
  if (item.acceptance_criteria.length) {
    const list = el("ul", undefined, "criteria");
    for (const criterion of item.acceptance_criteria) {
      const entry = el("li", undefined, item.status === "done" ? "met" : "");
      const mark = el("span", undefined, "mark");
      if (item.status === "done") mark.append(icon("check"));
      entry.append(mark, el("span", criterion));
      list.append(entry);
    }
    sections.push(block("Done when", list));
  }
  if (item.type !== "task") sections.push(breakdown(item));
  const needs = [...item.dependencies, ...item.blocked_by.filter((id) => !item.dependencies.includes(id))];
  if (needs.length) {
    const list = el("div", undefined, "rows");
    for (const id of needs) {
      const need = byId.get(id);
      const entry = button(undefined, "row", () => select(id));
      entry.append(stateDot(need.status), el("span", need.title, "row-title"), pill(need.status));
      list.append(entry);
    }
    sections.push(block("Depends on", list));
  }
  sections.push(activity(item));

  const meta = el("p", `Added ${fmtDate(item.created_at)} · Updated ${ago(item.updated_at)}`, "muted meta");
  const children = [top];
  if (trail.childNodes.length) children.push(trail);
  children.push(el("h2", item.title), summary);
  if (state.error) children.push(el("p", state.error, "inline-error"));
  drawer.replaceChildren(...children, ...sections, meta);
  drawer.scrollTop = scrollTop;
}

function breakdown(item) {
  const list = el("div", undefined, "rows");
  for (const id of item.children) {
    const child = byId.get(id);
    const entry = button(undefined, "row", () => select(id));
    entry.append(stateDot(child.status), el("span", child.title, "row-title"));
    if (child.children.length) entry.append(el("span", `${percent(child)}%`, "pct"));
    entry.append(pill(child.status));
    list.append(entry);
  }
  if (!item.children.length) list.append(el("p", "Not broken down yet.", "muted"));
  const add = button(`+ Add ${CHILD_TYPE[item.type]}`, "link", () => openCreate(CHILD_TYPE[item.type], item.id));
  return block("Breakdown", list, add);
}

const FIELD_LABELS = { title: "title", description: "description", acceptance_criteria: "done-when list", dependencies: "dependencies" };

function activity(item) {
  const timeline = el("div", undefined, "timeline");
  for (const event of [...item.history].reverse()) {
    const entry = el("div", undefined, "event");
    let label = "Added to the plan";
    if (event.action === "commented") label = "Note";
    else if (event.action === "updated") {
      label = event.changes.status
        ? statusVerb(event.changes.status.from, event.changes.status.to)
        : `Updated ${Object.keys(event.changes).map((key) => FIELD_LABELS[key] || key).join(", ")}`;
    }
    entry.append(el("span", `${label} · ${event.actor} · ${ago(event.at)}`, "event-label"));
    if (event.action === "commented") entry.append(el("p", event.changes.comment.to.body, "quote"));
    timeline.append(entry);
  }

  const form = el("form", undefined, "note-form");
  const area = el("textarea");
  area.rows = 3;
  area.required = true;
  area.placeholder = "Add a note, decision or evidence";
  area.value = drafts.get(item.id) || "";
  area.oninput = () => drafts.set(item.id, area.value);
  const submit = el("button", "Add note", "primary small");
  submit.type = "submit";
  form.append(area, submit);
  form.onsubmit = async (event) => {
    event.preventDefault();
    const actor = await who();
    if (!actor) return;
    act(async () => {
      await api(`${itemPath(item.id)}/comments`, "POST", { body: area.value, actor, revision: byId.get(item.id).revision });
      drafts.delete(item.id);
    });
  };
  return block("Activity", form, timeline);
}

// The store speaks in IDs; people think in titles.
function humanize(message) {
  return message.replace(/\b[A-Z]{3,4}-[1-9][0-9]*\b/g, (id) => (byId.has(id) ? `"${byId.get(id).title}"` : id));
}

// Runs a change, then reloads so the drawer always reflects what the store accepted.
async function act(change) {
  state.error = "";
  try {
    await change();
  } catch (error) {
    state.error = /^Stale revision/.test(error.message) ? "This item was just updated elsewhere and has been refreshed. Try again." : humanize(error.message);
  }
  await refresh(true).catch(report);
}

/* ---------- who you are ---------- */

// A plain label kept in this browser; there is deliberately no validation or sign-in.
let fallbackName = "";

function currentName() {
  try {
    return (localStorage.getItem(NAME_KEY) || "").trim();
  } catch (error) {
    return fallbackName;
  }
}

function saveName(name) {
  fallbackName = name;
  try {
    localStorage.setItem(NAME_KEY, name);
  } catch (error) {
    // Storage is blocked: the name lasts until the page is closed.
  }
}

function renderMe() {
  const name = currentName();
  $("#me-avatar").replaceChildren(name ? document.createTextNode([...name][0].toUpperCase()) : icon("user"));
  $("#me-name").textContent = name || "Add your name";
  $("#me-hint").textContent = name ? "Change name" : "Needed to edit";
  $("#me").classList.toggle("unset", !name);
  $("#me").setAttribute("aria-label", name ? `Acting as ${name}. Change name` : "Add your name");
}

// Resolves to the saved name, or "" if the dialog was dismissed.
function askName() {
  const dialog = $("#name-dialog");
  dialog.returnValue = "";
  $("#name-input").value = currentName();
  dialog.showModal();
  $("#name-input").select();
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue ? currentName() : ""), { once: true });
  });
}

const who = async () => currentName() || askName();

$("#me").onclick = () => askName();
$("#cancel-name").onclick = () => $("#name-dialog").close();
$("#name-form").onsubmit = (event) => {
  event.preventDefault();
  const name = $("#name-input").value.trim();
  if (!name) return;
  saveName(name);
  renderMe();
  $("#name-dialog").close("saved");
};

/* ---------- create dialog ---------- */

function fillParents(selected) {
  const type = $("#create-type").value;
  const parent = $("#create-parent");
  parent.replaceChildren();
  parent.disabled = type === "phase";
  parent.required = type !== "phase";
  if (type === "phase") {
    parent.append(new Option("Top level", ""));
    return;
  }
  parent.append(new Option("Choose…", ""));
  for (const item of items.filter((entry) => entry.type === PARENT_TYPE[type])) {
    const above = byId.get(item.parent_id);
    parent.append(new Option(above ? `${above.title} › ${item.title}` : item.title, item.id));
  }
  if (selected) parent.value = selected;
}

function openCreate(type = "phase", parentId = "") {
  $("#create-error").textContent = "";
  $("#create-type").value = type;
  fillParents(parentId);
  $("#create-dialog").showModal();
  $("#create-form").elements.title.focus();
}

$("#create-type").onchange = () => fillParents();
$("#new-item").onclick = () => openCreate();
$("#cancel-create").onclick = () => $("#create-dialog").close();
$("#create-form").onsubmit = async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = Object.fromEntries(new FormData(form));
  data.parent_id = data.type === "phase" ? null : data.parent_id;
  data.acceptance_criteria = data.acceptance_criteria.split("\n").map((line) => line.trim()).filter(Boolean);
  const submit = form.querySelector('[type="submit"]');
  submit.disabled = true;
  try {
    data.actor = await who();
    if (!data.actor) return;
    const created = await api("/api/items", "POST", data);
    $("#create-dialog").close();
    form.reset();
    state.filter = "all";
    state.query = "";
    $("#search").value = "";
    await refresh(true);
    select(created.id);
  } catch (error) {
    $("#create-error").textContent = humanize(error.message);
  } finally {
    submit.disabled = false;
  }
};

/* ---------- state, rendering and loading ---------- */

function select(id) {
  state.selected = id;
  state.error = "";
  if (id) {
    for (const parent of ancestors(byId.get(id))) state.open.add(parent.id);
    if (location.hash !== `#${encodeURIComponent(id)}`) history.pushState(null, "", `#${encodeURIComponent(id)}`);
  } else if (location.hash) {
    history.pushState(null, "", location.pathname + location.search);
  }
  renderAll();
}

function renderMain() {
  const [title, subtitle] = VIEWS[state.view];
  $("#page-title").textContent = title;
  $("#page-sub").textContent = subtitle;
  $("#plan-controls").hidden = state.view !== "plan";
  $("#board-controls").hidden = state.view !== "board";
  for (const node of document.querySelectorAll("[data-view]")) {
    node.classList.toggle("active", node.dataset.view === state.view);
    if (node.dataset.view === state.view) node.setAttribute("aria-current", "page");
    else node.removeAttribute("aria-current");
  }
  for (const node of document.querySelectorAll("[data-filter]")) node.setAttribute("aria-pressed", String(node.dataset.filter === state.filter));
  for (const node of document.querySelectorAll("[data-level]")) node.setAttribute("aria-pressed", String(node.dataset.level === state.level));
  $("#expand-all").disabled = $("#collapse-all").disabled = state.filter !== "all" || Boolean(state.query);
  if (!loaded) return;
  const content = $("#content");
  const root = el("div");
  if (state.view === "plan") renderPlan(root);
  else if (state.view === "board") renderBoard(root);
  else renderActivity(root);
  content.replaceChildren(...root.childNodes);

  const leaves = items.filter((item) => !item.children.length);
  const done = leaves.filter((item) => item.status === "done").length;
  const overall = leaves.length ? Math.round((100 * done) / leaves.length) : 0;
  $("#overall-pct").textContent = `${overall}%`;
  $("#overall-bar").firstElementChild.style.width = `${overall}%`;
  $("#overall-bar").classList.toggle("full", overall === 100);
  $("#overall-text").textContent = leaves.length ? `${done} of ${leaves.length} tasks done` : "Nothing planned yet";
}

function renderAll() {
  renderMain();
  renderDrawer();
}

function initialOpen() {
  const open = new Set(items.filter((item) => !item.parent_id).map((item) => item.id));
  for (const item of items) {
    if (item.status !== "in_progress" && item.status !== "blocked") continue;
    open.add(item.id);
    for (const parent of ancestors(item)) open.add(parent.id);
  }
  return open;
}

const hashId = () => decodeURIComponent(location.hash.slice(1));

async function load(force) {
  const [data, current] = await Promise.all([api("/api/items"), api("/api/project")]);
  $("#error").hidden = true;
  const raw = JSON.stringify([data, current]);
  if (raw === snapshot && !force) return;
  snapshot = raw;
  project = current;
  items = data.items;
  byId = new Map(items.map((item) => [item.id, item]));
  $("#project-key").textContent = project.key;
  $("#demo-tag").hidden = $("#demo-banner").hidden = !project.is_demo;
  if (!loaded) {
    loaded = true;
    state.open = initialOpen();
    if (byId.has(hashId())) state.selected = hashId();
    for (const parent of state.selected ? ancestors(byId.get(state.selected)) : []) state.open.add(parent.id);
  }
  if (state.selected && !byId.has(state.selected)) state.selected = null;
  renderMain();
  // Don't rebuild the drawer under someone who is typing in it.
  if (force || !$("#drawer").contains(document.activeElement)) renderDrawer();
}

function refresh(force = false) {
  queue = queue.catch(() => {}).then(() => load(force));
  return queue;
}

/* ---------- wiring ---------- */

$("#search").oninput = (event) => {
  state.query = event.target.value.toLowerCase().trim();
  renderMain();
};
for (const node of document.querySelectorAll("[data-view]")) {
  node.onclick = () => {
    state.view = node.dataset.view;
    renderMain();
  };
}
for (const node of document.querySelectorAll("[data-filter]")) {
  node.onclick = () => {
    state.filter = node.dataset.filter;
    renderMain();
  };
}
for (const node of document.querySelectorAll("[data-level]")) {
  node.onclick = () => {
    state.level = node.dataset.level;
    renderMain();
  };
}
$("#board-phase").onchange = (event) => {
  state.phase = event.target.value;
  renderMain();
};
$("#expand-all").onclick = () => {
  state.open = new Set(items.filter((item) => item.children.length).map((item) => item.id));
  renderMain();
};
$("#collapse-all").onclick = () => {
  state.open = new Set();
  renderMain();
};
window.addEventListener("popstate", () => {
  state.selected = byId.has(hashId()) ? hashId() : null;
  renderAll();
});
document.addEventListener("keydown", (event) => {
  if (document.querySelector("dialog[open]")) return;
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName);
  if (event.key === "Escape" && state.selected) select(null);
  else if (event.key === "/" && !typing) {
    event.preventDefault();
    $("#search").focus();
  }
});

refresh().catch(report);
renderMain();
renderMe();
// Polling is quiet: nothing re-renders unless the plan actually changed.
setInterval(() => refresh().catch(report), 5000);
