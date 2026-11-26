# Agent Plan

A local, Git-backed planning PoC with **zero third-party runtime dependencies**.
Requires Python 3.9+ on macOS/Linux and a modern browser. No Django, Node,
database server, cloud service, or LLM API key.

## Quick start for a new application

### 0. Install Agent Plan (once per machine)

```sh
pipx install /path/to/agent-plan     # or: pipx install git+<this repo's URL>
```

[pipx](https://pipx.pypa.io/) puts the `agent-plan` command on your `PATH` in an
isolated environment; run `pipx ensurepath` once if the command isn't found.
Without pipx, `python3 -m pip install --user /path/to/agent-plan` also works if
pip's user `bin` directory is on `PATH`. Installation downloads `setuptools`
to build the package; Agent Plan itself has no runtime dependencies. After
pulling a new version, run `pipx install --force /path/to/agent-plan`.

### 1. Create your application's repository

```sh
mkdir my-shop && cd my-shop
git init
```

An existing repository works too; run the following from its root.

### 2. Run `agent-plan init`

```sh
agent-plan init              # or: agent-plan init --key SHOP
```

This sets up everything in the current directory:

| File | Purpose |
| --- | --- |
| `.work/project.json` | The plan's project key and ID counter; items go in `.work/items/` |
| `.github/skills/work-planning/SKILL.md` | The skill that teaches Copilot how to plan and track work with `agent-plan` |
| `.github/copilot-instructions.md` | Tells Copilot to use the skill for planning and to keep sensitive data out of work items. Existing content is kept; Agent Plan's section is added between `<!-- agent-plan:start -->` and `<!-- agent-plan:end -->` markers |
| `.gitignore` | Ignores Agent Plan's local lock and temp files (not the plan itself) |

The **project key** prefixes every item ID (`SHOP-1`, `SHOP-2`, ...). It is derived
from the directory name unless you pass `--key` with 3-4 uppercase letters, and
it cannot be changed later. Re-running `agent-plan init` is safe: it never touches
work items and refreshes the skill and instructions to the installed version.
If you edit the generated skill, delete its "Managed by agent-plan init" line
so future runs keep your copy.

Commit these files:

```sh
git add .github .gitignore .work
git commit -m "Set up Agent Plan"
```

### 3. Work with Copilot as normal

Open the repository in VS Code. Copilot reads `.github/copilot-instructions.md`
automatically and loads the skill when you ask about planning (ensure custom
instructions and agent skills are enabled in your Copilot settings). For example:

> Plan an MVP for a shop where customers can browse products and check out.
> Don't implement anything yet.

> Implement the next ready task.

Copilot creates and updates work items with the `agent-plan` CLI, records
verification evidence as comments and marks tasks done. Commit `.work/` changes
alongside the code they describe. The instructions guide Copilot but don't
enforce anything, so review its plan changes like any other diff.

### 4. View the plan

```sh
agent-plan ui
```

This opens the plan in your browser and keeps running in that terminal; changes
made by Copilot appear within five seconds. Press **Ctrl-C** to stop it. Use a
separate terminal (or a VS Code terminal tab) so it doesn't block your other
work. If port 8765 is in use, for example by another repository's UI, it uses
the next free port and prints the URL. Options: `--port 9000`, `--no-browser`.
The UI is only needed by people; Copilot uses the CLI.

Run `agent-plan --help` for all commands.

## Developing Agent Plan itself

Inside this repository you can run the tool without installing it, using
`python3 -m agent_plan` in place of `agent-plan`.

**Demo data is generated locally, not committed.** The generator in
`examples/create_demo.py` defines a simulated commerce-platform plan using the
key **DEMO**. Its output lives in Git-ignored `.demo-work/` and displays a demo
notice in both views. It is not evidence that the planned commerce system exists.

```sh
python3 -m examples.create_demo
python3 -m agent_plan --root .demo-work ui
```

Generate the demo once; on subsequent runs use only the `ui` command.
The generator refuses to overwrite an existing non-empty demo. Browse the plan
and board, read recent activity, add items, change statuses, and leave notes.

This repository's own `.github/skills/work-planning/SKILL.md` is for developing
the tool. The skill installed into applications is
[`agent_plan/templates/SKILL.md`](agent_plan/templates/SKILL.md), and their
Copilot instructions come from
[`agent_plan/templates/copilot-instructions.md`](agent_plan/templates/copilot-instructions.md).
Keep the workflow guidance in both skills consistent.

`--root` selects another plan directory and must precede the subcommand, e.g.
`agent-plan --root /path/to/project/.work ui`. `init` sets up Copilot files in
the directory containing `--root`; add `--data-only` to create only plan data.

## Work-item browser

The interface is a lightweight, human-readable view of a plan or of completed
work. It is deliberately not an issue tracker: no IDs to type, no revisions, no
raw history. Agents use the CLI/API for richer detail; people read and nudge the
plan here. The sidebar has three views and an overall progress summary.

- **Plan** shows phases, epics, features and tasks as tinted nested cards with
  status, progress and completion dates. Filter by All / Active / Up next /
  Blocked / Done, or search; matches keep their ancestors visible for context.
  Expand or collapse everything at once.
- **Board** shows To do / In progress / Blocked / Done columns for epics,
  features or tasks, optionally narrowed to one phase. Cards are read-only
  summaries; open one to change it. Drag-and-drop is not implemented.
- **Activity** is a feed of recent status changes and notes, grouped by day.
- Select any item to open a side panel with its trail, status, about text,
  "Done when" checklist, breakdown, prerequisites and timeline. Change its
  status or add a note there; **+ Add** creates a child with its parent filled in.
- **+ New** creates an item with a title, description and "Done when" outcomes.
  Prerequisites are not entered in the UI; set them through the CLI or API.
- Your name sits under the progress card. Click it to change it. It is a plain
  label kept in this browser's local storage (no sign-in, no checks), and every
  change or note you make is attributed to it, e.g. `tom`. Until a name is set,
  the first edit asks for one, so a new user of the repo is prompted automatically.
- **Up next** marks leaf work that is ready to start. **Waiting on** names the
  unfinished prerequisites an item added itself (inherited ones are omitted).
- **To do** is the display label for the stored `pending` status.
- Existing dependency and completion rules apply to every status change; a
  rejected change explains why using item titles.

The page polls every five seconds and re-renders only when the plan changes.
It never replaces the open panel while you are typing, and unsent notes are kept
per item. If an item was updated elsewhere first, the UI refreshes and asks you
to try again.

## Large-system demo

The generator creates **120 items: 3 phases, 9 epics, 27 features and 81 tasks**.

- **MVP:** customer/platform foundation, product discovery, shopping and ordering.
  Foundation is complete; product browsing is active and cart implementation is ready;
  inventory is blocked on a warehouse decision, which also gates checkout.
- **Beta:** merchant administration, fulfillment and operational reliability.
  These items inherit the unfinished MVP phase prerequisite.
- **Launch:** live payments, growth capabilities and production readiness.
  These remain pending behind the beta release.

Each feature has contract, implementation and verification tasks, including real
dependency links across epics. Open `DEMO-35` to see a blocker comment
and status history, `DEMO-15` for completion history, `DEMO-41` for
cross-feature blockers, or `DEMO-1` for an overall progress rollup.
All demo progress/evidence is **simulated**, not a claim that a commerce app exists.

To regenerate the same scenario in a **new, empty** directory:

```sh
python3 -m examples.create_demo --root /tmp/commerce-demo
python3 -m agent_plan --root /tmp/commerce-demo ui
```

The generator initializes a demo project (default key `DEMO`; override with
`--key SHOP`). Normal `init` projects are **not** marked as demos;
use `init --key DEMO --demo` to explicitly initialize another simulated plan
(this creates plan data only, without Copilot setup).

The generator refuses any non-empty plan, prevalidates the complete scenario,
and never deletes or resets existing work. Its writes are per item, so after a
process interruption use a new directory rather than overwriting partial data.

## Architecture

```text
Agent + planning skill ---- CLI -------+
                                      |
Browser (agent-plan ui) -- HTTP API --+-- shared Store -- .work/items/<id>.json
                                                         |
                                                         Git
```

**Recommendation:** one canonical, formatted JSON file per work item, with
comments and audit events embedded in that item's file. Files are data, not
generated planning prose. The CLI, API and UI operate on the same store, so an
agent update appears in the browser without a synchronization service.

| Level | Meaning | Required parent |
| --- | --- | --- |
| Phase | A milestone delivery, such as MVP | None |
| Epic | A major capability or user-facing outcome | Phase |
| Feature | A distinct building block with measurable value | Epic |
| Task | A granular implementation or verification unit | Feature |

Every item has an ID, title, description, acceptance criteria, parent,
dependencies, status, timestamps, revision, comments and history. Initialize
once with a **3-4 uppercase letter project key**, such as `APP` or `SHOP`.
The store assigns immutable IDs `APP-1`, `APP-2`, etc. across **all four levels**
using a single sequence, not a separate counter per type. Titles can change
without changing IDs. Callers must use the ID returned by creation, not supply
or guess one. Project key, next number and demo setting live in the tracked
`.work/project.json`. Reinitializing with a different key or demo setting is
rejected. Legacy slug-only directories require migration, not reinitialization;
fresh demo generation uses numbered IDs throughout. Store lists follow creation order,
not dependency order.
Schema version is `1`.

### Workflow and invariants

- Status is explicit: `pending`, `in_progress`, `blocked`, or `done`.
- Dependencies are prerequisite IDs, not ordering hints. They can cross epics
  and phases. Only **explicitly done** prerequisites unblock work.
- Parent prerequisites are inherited by descendants. A later phase can depend
  on the earlier phase without duplicating that dependency on every task.
- `ready` means pending with no unfinished prerequisites. `blocked_by` also
  identifies waiting items that remain pending; `blocked` is an explicit
  workflow status for an impediment, not an automatically assigned label.
- Starting or completing an item requires its prerequisites to be done.
- Closing a phase, epic or feature requires at least one child and all direct
  children done. Closure is explicit, allowing review/consolidation first.
- Parent progress is calculated from terminal descendants (normally tasks).
  Empty aggregates count as one unfinished leaf until they are decomposed.
  A 100% rollup does **not** silently close the parent.
- Hierarchy errors, unknown dependencies and cycles are rejected before writing.
  The cycle check includes inherited prerequisites and parent completion edges.
- Reopening work cannot leave completed parents or active/completed dependents
  invalid. Reopen ancestors top-down and return dependents to pending/blocked
  before reopening a prerequisite. Record why in a comment.
- There is no destructive delete or reparent API in the PoC.

Writes use a store-wide advisory file lock plus atomic replacement and fsync.
Status edits and comments rewrite **only that item**, not its parents or a giant
plan. Creation also advances `project.json` under that same lock, reserving the
number before writing the item. An interrupted or failed write can leave a gap;
allocated numbers are never deliberately reused. API changes require the revision read by the caller; stale
updates receive `409`, preventing overwrites of concurrent edits. The CLI also
supports `--revision`; without it, commands apply to the latest state under the
lock. Append-only comments and audit events record actor, time and old/new values.
No-op edits do not create revisions.

### Why not SQLite in Git?

You **can** commit a SQLite database, but it is binary: ordinary Git diffs are
not readable, merging concurrent edits is difficult, and copying an active
database without its WAL/using SQLite's backup API can produce an incomplete
snapshot. It is a good local query engine, not the best canonical format for
your stated source-control workflow.

JSON gives you independently reviewable items and ordinary Git diffs. Compared
with YAML, it needs no parser dependency and has fewer ambiguous type rules.
Compared with Markdown front matter, it makes comments, histories and references
structured without building a bespoke parser.

If this grows, add a **rebuildable, gitignored SQLite index** over these files,
not a second authoritative store. Django/DRF would be sensible later if you need
accounts, permissions or shared hosting; FastAPI adds dependencies without being
necessary for this local PoC. A Jira adapter could eventually map the same IDs
and relationships to remote issues.

## Agent skill

The repository-local skill is at
[`.github/skills/work-planning/SKILL.md`](.github/skills/work-planning/SKILL.md).
It teaches decomposition, measurable acceptance criteria, dependency-aware task
selection, progress notes, verification evidence and phase consolidation.

Example prompt for a skill-capable agent:

> Use the work-planning skill to plan an MVP for a personal expense tracker.
> Persist phases, epics, features and tasks in `.work`. Do not implement the
> application yet. Include acceptance criteria and actual dependencies.

The skill is instructions for an existing agent, **not an autonomous LLM
service bundled with this tool**. There is no model dependency. Hosts supporting
repository `.github/skills` can discover it; otherwise supply the skill as agent
context. `agent-plan init` installs it into other repositories.

## CLI workflow

Every successful command emits JSON; errors go to stderr with nonzero exit.

```sh
python3 -m agent_plan --root /tmp/my-plan init --key APP --data-only
python3 -m agent_plan --root /tmp/my-plan create phase "MVP delivery" \
  --accept "A user can complete the core journey end-to-end"
python3 -m agent_plan --root /tmp/my-plan create epic "Account access" --parent APP-1
python3 -m agent_plan --root /tmp/my-plan create feature "Sign in" --parent APP-2
python3 -m agent_plan --root /tmp/my-plan create task "Implement sign-in endpoint" \
  --parent APP-3 --description "Validate credentials and issue a session" \
  --accept "Valid credentials create a session; invalid credentials are rejected"
python3 -m agent_plan --root /tmp/my-plan create task "Implement sign-in form" \
  --parent APP-3 --depends-on APP-4

python3 -m agent_plan --root /tmp/my-plan project
python3 -m agent_plan --root /tmp/my-plan list --ready --type task
python3 -m agent_plan --root /tmp/my-plan show APP-4
python3 -m agent_plan --root /tmp/my-plan update APP-4 --status in_progress --actor builder --revision 1
python3 -m agent_plan --root /tmp/my-plan comment APP-4 \
  "Implemented endpoint; credential rejection tests passed." --actor builder --revision 2
python3 -m agent_plan --root /tmp/my-plan update APP-4 --status done --actor builder --revision 3
python3 -m agent_plan --root /tmp/my-plan validate
```

These IDs assume a fresh empty project and no other writers; in actual agent
workflows always read the returned `id` and `revision` before the next command.

Repeat `--accept` and `--depends-on` for multiple entries. On update they
**replace** the existing list, not append to it. Use `--clear-acceptance` or
`--clear-dependencies` to empty the list. Editable fields: title, description,
acceptance criteria, dependencies and status. IDs, types, parents and audit data
are immutable through the tool. `python3 -m agent_plan --help` lists commands.

## HTTP API

The same rules apply to all routes. Mutations require `Content-Type:
application/json`. `actor` defaults to `agent`; use meaningful agent/human names.

| Method | Route | Body / output |
| --- | --- | --- |
| GET | `/api/project` | Project key, next number and is_demo flag |
| GET | `/api/items` | `{ "items": [...] }` |
| GET | `/api/items/<id>` | Item with children, ready, blocked_by, progress |
| POST | `/api/items` | type, title, optional parent_id and other creation fields, optional actor; omit id; returns `201` with assigned id |
| PATCH | `/api/items/<id>` | Editable fields, actor, required revision |
| POST | `/api/items/<id>/comments` | body, actor, required revision |

```sh
curl http://127.0.0.1:8765/api/items
curl -X POST http://127.0.0.1:8765/api/items/DEMO-1/comments \
  -H 'Content-Type: application/json' \
  -d '{"body":"Milestone reviewed.","actor":"human","revision":1}'
```

For the comment example, replace `DEMO-1` and `revision` with an actual item's ID
and current revision. `400` means invalid input/workflow, `404` unknown item or
route, `409` stale revision, and `500` unreadable/corrupt storage.
Reload and deliberately reconcile a stale edit rather than blindly retrying.

The browser UI polls this API every five seconds and submits each change with the
revision it last loaded.

## Source control

For this tool repository, commit the demo **generator**, not its output:
`.demo-work/` is ignored. Keep `.work/` for the tool's real development backlog;
it is deliberately **not** ignored. There is no need to check in 120 demo files
because `python3 -m examples.create_demo` recreates the scenario.

Commit `.work/project.json` **and** `.work/items/*.json` alongside the code that realizes the work.
The lock and temporary files are gitignored.

```sh
python3 -m agent_plan validate
git add .work/project.json .work/items
git diff --cached
git commit -m "Track MVP implementation progress"
```

The tool never stages or commits automatically. Different-item edits merge
naturally. Concurrent edits to the **same** item across branches still require
manual reconciliation: retain both comments/events, reconstruct sequential
revisions and consistent state, then run `validate`. The local lock does not
coordinate different clones or manual file editors. **Independent clones or
branches can allocate the same number.** For this PoC, serialize item creation
in one authoritative working copy and sync before creating elsewhere. Creating
on both sides requires manual ID/reference/history reconciliation as well as
merging the counter; never resolve a collision by silently overwriting a file.
Keep `next_number` greater than every existing number (and retain the higher
reserved counter, including gaps). Validation rejects stale counters.
Stop writers during Git
checkout/merge. A repo convention/CI validation is preferable to pretending
text storage eliminates all conflicts.

## Verification and PoC boundaries

```sh
python3 -m unittest discover -s tests -v
python3 -m agent_plan --root .demo-work validate
```

For a real initialized backlog, use `python3 -m agent_plan validate` instead.

Tests cover invalid hierarchy/input, dependency cycles, inherited blockers,
closure/reopening rules, history, comments, persistence, concurrent writers,
revision conflicts, API errors and loopback-only request checks.

This is a small trusted-local tool, not a hardened multi-user web service.
It binds only to `127.0.0.1`, rejects foreign Host/Origin headers, requires JSON
mutations, caps request bodies and serves only allowlisted static files.
It has no authentication: any trusted local process can act as any actor. Don't
expose it through a proxy/tunnel or put secrets in work items. Use a local
filesystem, not NFS/cloud-sync storage. Python's built-in HTTP server and POSIX
`fcntl` locking are intentional PoC choices; native Windows support is not yet
implemented (WSL works). All items are loaded/validated per request, so this
targets small project plans rather than Jira-scale datasets. Work-item writes
are atomic individually; a whole-plan bulk transaction is not provided.
