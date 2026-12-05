# Implementation Plan: One session per goal or item per day (#70)

Spec: the issue's acceptance criteria ([#70](https://github.com/jan-mcsparin/goals-to-actions-api/issues/70); brief `design-review-round-1.md`, table F, C1). Tasks: [`todo.md`](todo.md). (Plans for earlier specs are in git history.)

## Overview

A goal added on Friday got two sessions on Saturday. The cause is a mismatch: `goal_slots` and `item_slots` count the days left **including today**, but a mid-week change places **from tomorrow** (`fill_goal`, `fill_item`, `rework_item`: `today + 1`). Three sessions made for Fri–Sun are placed on Sat–Sun, and `spread` wraps round ("one on each day, then the rest again"); `beside` falls back to "the lightest day" the same way.

One PR in the API, branch `planner-one-per-day`, closing #70. No schema change.

## Architecture decisions

- **The planner never puts two of one source on a day.** `spread` and `beside` return at most one task per day; `place` leaves the rest unplaced. Fixed-day items are unchanged. A second session put on a day by hand is still allowed (the planner only reads it as a day taken).
- **What's made matches what can be placed.** The days counted for making slots and the first day for placing are the same day, so nothing is made that can't go on a day. A raised target or a resumed goal counts only the free days (from that day on, without one of the goal's tasks); the rest aren't made and lapse, as missed sessions do.
- **The first day is today** (decision, Jan): matches the design (`c11-first-goal-today`, the prototype's `7 - TODAY`) and the issue's test ("added on Saturday gives Sat + Sun"). Product rule 4's "on later days" becomes "from today on". *Alternative:* keep later days and count from tomorrow (added Saturday gives Sunday only; added Sunday gives none this week).
- **How many fit.** `createGoal` and `setWeeklyTarget` return `Goal` plus `sessionsThisWeek` (the goal's sessions in the current week after the save; empty without a target), so the phone can say "2 of 3 fit in what's left of this week". Additive only.

## Tasks

1. **The pure rule.** `spread` and `beside` at most one per day, `place` leaves the rest; `test_planner_rule.py` cases (more tasks than days, a group with earlier days on every free day, fixed-day unchanged). (S)
2. **Make only what fits, from one first day.** `fill_goal`, `fill_item`, `rework_item` place from the same day the slots count from; a raise or resume counts free days. Through the client in `test_planner.py`/`test_goal_sessions.py`: a 3-a-week goal added Saturday gives Sat + Sun; added Friday, Fri/Sat/Sun one each; two goals added the same day don't stack; a raise with sessions already on the remaining days adds none; a by-hand second session on a day stays; a flexible item ×3 added Saturday. (M)
3. **`sessionsThisWeek` on the two responses.** `SavedGoal` in `models.py`, the count query, routes; tests; `openapi.json`. (S)
4. **Docs and the check.** `../docs/product-rules.md` rules 2 and 4, `../docs/flows.md`, `specs/planner.md` (More tasks than days; As built), a mid-week start check in `../docs/checks/` (parent-repo branch). (S)

## Checkpoints

- After each task: ruff, format, mypy, pytest.

## Risks

- **Existing tests that expect stacking or later-days placement** will change; each is read before it's updated, not just flipped.
- **Next week once open:** its slots are whole-week, so nothing changes there; one test covers it.
