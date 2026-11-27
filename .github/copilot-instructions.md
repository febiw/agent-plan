<!-- agent-plan:start -->
## Work planning with Agent Plan

This repository tracks planned work with Agent Plan in `.work/`. When asked to
plan, break down, pick up, continue or report on work, follow the
`work-planning` skill in `.github/skills/work-planning/SKILL.md`; read it first.

- Use the `agent-plan` CLI from the repository root for every plan change.
  Never edit `.work/` JSON files by hand.
- Reuse the existing plan (`agent-plan list`) instead of creating a new one.
- When implementing, take a ready task, mark it in progress, record concise
  verification evidence as a comment, and mark it done only after its
  acceptance criteria are verified.
- Work items are committed to Git. Never write secrets, credentials, personal
  data, internal hostnames or raw logs into any work-item field or comment.
- People can view the plan with `agent-plan ui`.
<!-- agent-plan:end -->
