# Implementation Plan: Name goal sessions after the target's unit (#71)

Spec: [`specs/session-names.md`](../specs/session-names.md). Tasks: [`todo.md`](todo.md). (Plans for earlier specs are in git history.)

## Overview

A goal session is titled with the goal's label (`make_sessions` passes `goal.label` to `add_generated`). A count target's sessions should read as its unit in the singular ("Lifting session"); an amount target's keep the label. A change of unit, kind or (for amount) label renames the open sessions that still carry the old generated title.

One PR in the API, branch `session-names`, closing #71. One query added, no migration. A docs-repo PR for `data-model.md` and the goals check.

## Architecture decisions

- **Decisions 2 and 3 settled with Jan, 2026-12-04, as recommended:** sessions made before this ships keep their titles; the API works the title out and stores it on the task.
- **`session_title(kind, unit, label)` is pure** (`app/goals/sessions.py`), so one rule serves making and renaming.
- **Renaming is by title match, week by week.** For each open week from the changed one on, the old title is `session_title` of the target in force there before the save, the new title of the one in force after. One query renames a goal's open `weekly_target` sessions for that week whose title is the old one. A session renamed by hand (#72) or made before this ships doesn't match, so it stays.
- **A goal rename** uses the same query with the old and new label, in each open week whose target is an amount. `update` takes `today` (the route already has it) to know the open weeks.

## Tasks

1. **The rule.** `session_title` and the singular rule; a table test. (XS)
2. **New sessions take it.** `make_sessions` takes the title; `active_goals` hands back the target, `fill_goal` already has it. Tests: a count goal made mid-week, an amount goal, a week opened on Sunday evening, a raised target; existing tests that expect the label updated. (S)
3. **A unit or kind change renames.** `RenameGoalOpenSessions` in `db/queries/tasks.sql`, `sqlc generate`; `set_weekly_target` renames per open week. Tests: unit change in both open weeks; a done, a dropped and a hand-renamed one stay; count → amount and back; the audit action is `set weekly target`. (M)
4. **A goal rename renames amount sessions.** `update` takes `today`; tests: amount goal's open sessions follow the label, a count goal's don't; audit action `update goal`. (S)
5. **Contract and docs.** `WeeklyTargetInput.unit` description, `openapi.json`; `specs/goals-targets.md` and `week-turnover.md` As built lines, `specs/README.md` row; this spec's status. Docs repo (own branch and PR): `data-model.md` (unit names sessions; a session's title), `checks/02-goals.md` (sessions read "Lifting session"). (S)

## Checkpoints

- After each task: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .`, the touched tests.
- After task 5: the full suite, run by a Sonnet agent; then review, the PRs, and #71 on the project board.

## Risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| A unit that singularises badly ("series" → "Sery") | Low | The person can type the singular; the title is only text. |
| Two weeks with different targets get one rename | Med | Rename per week, from that week's own old and new target. |
| Tests elsewhere assert a session's title is the goal label | Low | Found by the full suite in task 2; updated there. |

## Open questions

None.
