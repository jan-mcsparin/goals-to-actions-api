# Spec: Name goal sessions after the target's unit

Status: draft, 2026-12-04; decision 1 settled with Jan the same day; finalised when its plan is written. Issue: [#71](https://github.com/jan-mcsparin/goals-to-actions-api/issues/71). From the [design review round 1 brief](../../docs/briefs/design-review-round-1.md), table F (H5); screen `c11-first-goal-today`. An addition to `goals-targets` and `week-turnover`. The front end's [#119](https://github.com/jan-mcsparin/goals-to-actions-web-frontend/issues/119) shows the result; it needs no spec.

## Objective

A goal session is titled with the goal's label, so a day with two sessions reads "Bench 175, squat 250 · Bench 175, squat 250". It should read "Lifting session", with the goal shown under it, as a recurring task reads "Take out the trash".

References: [`goals-targets`](goals-targets.md) (targets, units), [`week-turnover`](week-turnover.md) (`make_sessions`), [`recurring-edit`](recurring-edit.md) (renaming an item's open tasks); [`data-model.md`](../../docs/data-model.md) (`weekly_targets.unit`).

## What changes

1. **A count target's sessions are titled with its unit in the singular, first letter capitalised:** "lifting sessions" → "Lifting session", "runs" → "Run", "yoga classes" → "Yoga class". The rule is a small function in `app/goals/` with no dictionary: `-ies` → `-y`, `-sses`, `-ches`, `-shes`, `-xes` → drop `-es`, any other `-s` but `-ss` → drop `-s`, anything else as typed. A unit it gets wrong can be fixed by typing the singular; the title is only text.
2. **An amount target's sessions keep the goal's label** (decision 1).
3. **The title is stored on the task when it's made,** as now (`add_generated`'s `title`); nothing is worked out on the read. The week read already carries `goalLabel`, which the phone shows under the title.
4. **Changing the unit renames open sessions** in the weeks the new target applies to (the target week and, once open, next week), but only those still titled what the old unit gave. A session the person renamed in the task sheet (#72) keeps its name. Done, dropped and lapsed sessions keep theirs.
5. **Changing between count and amount** renames the same way: an open session titled from the old rule takes the new rule's title.
6. **Renaming the goal** renames open sessions of an amount target still titled with the old label, the same rule as 4. Count sessions don't change. (Today a goal rename changes no sessions at all.)
7. **Sessions made before this ships keep their titles** (decision 2).

## Not in this

- A stored session noun for amount targets ("over 4 runs"); see decision 1.
- Any change to the request or response models. `openapi.json` changes only in descriptions (`WeeklyTargetInput.unit`: "Plural, as in '3 lifting sessions'. A count target's sessions are named after it in the singular.").
- The front end: the session row's subtitle and toast are #119.

## Where the code changes

- `app/goals/sessions.py` (new): `session_title(kind, unit, label) -> str` and the singular rule, with no database access.
- `app/turnover/rules.py`: `make_sessions` takes the title from `session_title` and the week's target, not `goal.label`.
- `app/goals/rules.py`: `set_weekly_target` and `update` rename open sessions as in 4 to 6.
- `db/queries/tasks.sql`: `RenameGoalOpenTasks` (goal id, old title, new title, the weeks in play), like `RenameItemOpenTasks` but limited to rows in those weeks and to the old title. Then `sqlc generate`.
- Docs in the same PR: `data-model.md` (`tasks.title` for a session; `weekly_targets.unit` says it names sessions), `goals-targets.md` and `week-turnover.md` As built lines, this map.

## Testing

- `session_title` table test: the examples in 1, "glass" stays "Glass", "Pages" → "Page", an amount target gives the label.
- Through the client: a count goal created mid-week makes "Lifting session" tasks; a unit change renames open ones in both open weeks but not a done one, a dropped one or one renamed by hand; count → amount and back; a goal rename touches an amount goal's open sessions only; the audit action is unchanged (`set weekly target`, `update goal`).

## Success criteria

- [ ] New sessions of a count target are named after its unit in the singular; an amount target's after the goal.
- [ ] A unit, kind or (for amount) goal-name change renames open sessions that still carry the old generated title, and nothing else.
- [ ] Ruff, mypy, pytest pass; `openapi.json` regenerated; docs updated.

## Decisions

1 settled with Jan, 2026-12-04, as recommended; the rest are recommendations to settle when the plan is written.

1. **An amount target has no session noun** ("25 miles over 4 sessions": the unit is miles). **Settled: keep the goal's label** as the title for these. The alternatives are "Miles session" (reads badly) or a new optional field on the target, "Each one is a…" ("run"), which adds a column, a form field and a migration for one goal type. Revisit after the second design review if amount goals read badly.
2. **Sessions already made.** **Recommended: leave them.** Only the current week and next week hold open sessions, so the old titles are gone within a week; a data migration would need the singular rule in SQL.
3. **Where the title comes from.** **Recommended: stored by the API** (3). Building it on the phone would put a rule in the front end (ADR-008) and break the task sheet's per-task rename.
