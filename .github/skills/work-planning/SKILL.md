---
name: work-planning
description: Decompose software work into Git-backed phases, epics, features and tasks; track dependencies, comments, status history and milestone consolidation with Agent Plan.
---

# Work planning

Use this skill when planning a software system or resuming work tracked by
Agent Plan. It persists objective, independently tracked work items, not one
large mutable Markdown plan.

## Locate the tool and existing plan

In this repository, run `python3 -m agent_plan` from the repository root.
Data defaults to `.work/items/<id>.json`. For another project, run from the
tool's directory with `--root /absolute/path/to/project/.work` **before** the
subcommand. Do not assume the module is installed globally.

**Keep the tool's real backlog separate from its demo.** `.work/` is for
Agent Plan's own real work and may be committed. The generator
`python3 -m examples.create_demo` creates simulated commerce data in ignored
`.demo-work/`; browse it with `python3 -m agent_plan --root .demo-work serve`.
Commit the generator, not the demo output. Never treat demo completion,
comments or acceptance evidence as real work; `project` reports `is_demo`.

1. Read the user's outcome, constraints and existing code.
2. For an existing plan, run `python3 -m agent_plan project`,
   `python3 -m agent_plan list` and `python3 -m agent_plan validate`.
3. Inspect relevant existing items using `show <id>`. Reuse items rather than
   creating duplicate plans. Never overwrite a work directory.
4. If no plan exists, choose a 3-4 uppercase letter project key and run
   `init --key APP`. The key is immutable. Only use `--demo` for simulated work.
   All commands emit JSON. Initialization never overwrites existing work items.

## Never write sensitive data

Every work item, including its comments and history, is committed to Git and
visible to anyone with repository access. History is permanent: later edits
do not remove earlier values. Never put sensitive data in any field (title,
description, acceptance criteria, comments) or in `--actor`, including:

- Secrets: passwords, API keys, tokens, private keys, connection strings or
  credential-bearing URLs.
- Personal or customer data: names, emails, addresses, account or payment details.
- Internal-only details: private hostnames/IPs, security vulnerabilities
  before they are fixed, or confidential business information.
- Raw logs, stack traces, environment dumps or command output that may contain
  any of the above.

Summarize evidence instead, for example "integration tests pass against the
staging database", and refer to secrets by name or location ("the
`PAYMENTS_API_KEY` secret") rather than value. If sensitive data is written by
mistake, stop and tell the user; removing it requires rewriting Git history
and rotating any exposed credentials, which the tool cannot do.

## Decompose by outcome

Build exactly this hierarchy:

- **Phase**: a coherent milestone delivery (MVP, beta, later enhancement).
  Define an observable release outcome and exit criteria.
- **Epic**: a major functional capability or user-facing outcome within a phase.
- **Feature**: a distinct technical/business building block with measurable value.
- **Task**: a bounded implementation or verification work unit realizing a feature.
  Prefer tasks that one agent can finish and verify in a focused session.

IDs are allocated automatically, for example `APP-1`, `APP-2`, across all levels.
Never supply an ID to `create`, fabricate one, or predict the next number:
capture the returned `id` and reuse it for parents, dependencies and updates.
Describe what is included and the
definition of done. Attach concrete, testable acceptance criteria to each level;
avoid criteria like "works correctly" or "code complete." Preserve user scope.
Do not invent future phases or unrelated features just to fill the hierarchy.

Tasks should identify relevant code/integration points where known. Include
verification and directly related documentation work, but don't scatter
unnecessary subtasks. Where uncertainty prevents reliable decomposition,
create a bounded investigation task with a decision/evidence output.

Use dependencies only for actual prerequisites, not a convenient ordering.
Tasks can depend across features; features can depend across epics. A phase
dependency is inherited by descendants. Never make a child depend on its parent:
parents already require children for completion, so this creates a cycle.

Create parents and prerequisite items before their dependents. Persist incrementally
through CLI/API, not manual JSON edits. If a command fails, stop and resolve the
error; don't pretend the item was persisted or bypass validation. There is no
bulk-plan transaction, so inspect existing IDs before resuming a partial plan.

```sh
python3 -m agent_plan init --key APP
python3 -m agent_plan create phase "MVP delivery" \
  --description "Deliver the agreed core user journey" \
  --accept "The core journey passes an end-to-end demonstration"
python3 -m agent_plan create epic "Account access" --parent APP-1 \
  --accept "A user can authenticate and access their own workspace"
python3 -m agent_plan create feature "Sign in" --parent APP-2 \
  --accept "Valid users can sign in; invalid credentials cannot create sessions"
python3 -m agent_plan create task "Implement sign-in endpoint" \
  --parent APP-3 --accept "Tests cover valid and invalid credentials"
python3 -m agent_plan create task "Implement sign-in form" \
  --parent APP-3 --depends-on APP-4 \
  --accept "The form reports invalid credentials and navigates on success"
```

The numbered IDs above illustrate outputs from a new empty project. Substitute
the actual IDs returned by each creation; the example is not permission to
assume those numbers in an existing plan.

Use a meaningful `--actor` on mutations (for example `planner`, `builder`, or
`reviewer`). After decomposition run `validate`, then summarize persisted IDs,
milestone outcomes, assumptions and the first ready tasks.

## Execute and resume

1. Read the active phase and relevant comments/history.
2. Select work with `list --ready --type task`; use `show` to inspect its criteria,
   prerequisites and revision. Don't jump to a later phase whose prerequisite
   milestone hasn't been explicitly closed.
3. Claim by updating to `in_progress` with the revision just read. This is
   revision conflict detection, not an owner/lease system. If another agent
   changed the item, reload and coordinate instead of blindly retrying.
4. Implement within scope. Add comments for meaningful progress, decisions,
   blockers and verification evidence, not every shell command.
5. If waiting on work, leave it pending or mark blocked and explain why.
   Add genuine missing dependency IDs through an update; don't use prose alone.
6. Before `done`, verify the acceptance criteria and record evidence. If blocked
   or verification fails, do not mark done.
7. Refresh the item's revision before each subsequent mutation. A comment
   increments revision just like a status update.

```sh
python3 -m agent_plan show APP-4
python3 -m agent_plan update APP-4 --status in_progress --actor builder --revision 1
python3 -m agent_plan comment APP-4 \
  "Implemented credential validation; targeted endpoint tests pass." \
  --actor builder --revision 2
python3 -m agent_plan update APP-4 --status done --actor builder --revision 3
```

The literal revisions above are illustrative; always use the revision you read.
The HTTP equivalents are GET `/api/items/<id>`, PATCH that route, and POST
`/api/items/<id>/comments`, with JSON bodies and a required `revision` for edits.
No API server is needed for CLI use.

To edit lists, repeat `--accept` or `--depends-on`; an update replaces the whole
list, so include all retained entries. Use `--clear-dependencies` to empty it.
Never modify IDs, parent links, comments or audit history directly.

## Consolidate milestones

Completion is bottom-up and explicit: tasks, then features, then epics, then
phases. A 100% leaf rollup is evidence of child completion, not release approval.

Before closing a parent:

- Verify all child outcomes and parent acceptance criteria.
- Add a consolidation comment summarizing delivered capability, evidence,
  important decisions and any user-approved remaining limitations.
- Mark the parent done using its current revision.

Before moving phases, review integration/end-to-end behavior and the phase's
exit criteria. Don't manufacture successful evidence or close an incomplete
phase just to unblock later work. Reopen ancestors top-down and return affected
dependents to pending/blocked before reopening prerequisite work.

Run `validate` after planning and at consolidation. Work-item files belong in
source control alongside implementation changes, including `.work/project.json`
with its allocation counter. Local creation is serialized; separate Git clones
can still allocate conflicting numbers. Use one authoritative creator and sync
before creating elsewhere. Never overwrite colliding IDs during a merge.
Suggest a focused Git diff,
but never stage/commit unless requested or authorized.
