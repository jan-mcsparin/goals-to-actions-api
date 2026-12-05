# Implementation Plan: What the task sheet needs from the API (#72)

Spec: [`specs/task-edit.md`](../specs/task-edit.md). Tasks: [`todo.md`](todo.md). (Plans for earlier specs are in git history.)

## Overview

The front end's task sheet (#112) needs five things the API doesn't do yet: `updateTask` safe to queue, swap across weeks, a step into the bank or back to Later, steps in a hand order, and a hand rename that survives an edit to its recurring item. Everything else the sheet does already exists.

One PR in the API, branch `task-edit` (stacked on the spec PR #83), Part of #72 until the docs land. One migration (`tasks.step_position`). A parent-repo PR for `data-model.md` and `flows.md`.

## Architecture decisions

- **Decisions 1, 2, 5, 6 settled with Jan, 2026-12-05.** Decision 3 (the phone lists next week's bank first) is the front end's. **Decision 4 taken as recommended:** Later deletes the row in play.
- **Three small changes to the spec, for approval here:**
  1. **No 409 for a `timeOfDay` on a task with no day.** A task in the bank can already have a time (`addTask` allows it), and the rule would force the phone to send place before edit. Nothing needs it.
  2. **No `position` field on the steps the goal page returns.** The list comes back in hand order, which is all the phone needs for ↑ ↓.
  3. **A cross-week swap sent twice gives the same answer.** After the first, the bank task's row has left `bankWeek`, so `row_in_week` would 409 and fail `test_repeats.py`. The swap first checks whether it is already done (this task in `week`'s bank, the bank task on `day`, placed by hand) and returns.
- **Steps get a position when they're added** (`add`, under a one-off goal: last + 1). Dropped and done steps keep theirs; a deleted step leaves a gap, which ordering doesn't mind. Positions are unique per goal among undeleted steps, deferrable, as milestones' are.
- **`reorderSteps` mirrors `reorderMilestones`**: user lock, the goal must exist, the list must be exactly the goal's undeleted steps (dropped ones included, since the page lists them).

## Tasks

1. **`updateTask` is queueable.** `update` refuses (409) a task that isn't open; the route declares `NOT_ALLOWED`. Tests: rename a done, a dropped and a lapsed task → 409; a deleted one → 404; twice is one change. `test_queued_writes.py` gains `updateTask`; `specs/tasks-week.md` lists it. (S)
2. **A hand rename survives an item edit.** `RenameItemOpenTasks` also matches the old title; `recurring_items/rules.py` passes it. `sqlc generate`. Test: two open tasks of an item, one renamed by hand; edit the item's name → only the other takes it; edit its schedule only → the hand name stays. (S)
3. **Swap across weeks.** `Swap.bank_week` (optional, empty = `week`); `swap` takes the bank row from `bank_week`; when the weeks differ, the bank task must be added by hand (409 otherwise) and its row moves to `week` on the day, placed by hand (`move_task_week`); the already-swapped check (decision 3 above). Tests: next-week task ↔ this week's by-hand bank task; a goal session from this week's bank refused; next week not open refused; a day before today refused; sent twice, same answer. (M)
4. **A waiting step goes to the bank.** `move_to_bank` with no row in play: a by-hand open task gets a row in the current week's bank, set aside under a goal that isn't active; `week` isn't checked. Tests: a waiting step to the bank; under a paused goal, set aside; a done task 409. (S)
5. **Later.** `POST /tasks/{id}/later` (`sendTaskLater`): a step's row in play is deleted (soft, `deleted_at`), so it waits again; 409 for a task that isn't a step, a done one, or one in a closed week; sent again on a waiting step, nothing changes. Queueable: `test_queued_writes.py`, `test_repeats.py`, `test_other_user.py` where it applies, `specs/tasks-week.md`. (M)
6. **Steps keep a hand order.** Migration `tasks.step_position` (check ≥ 1, unique per goal among undeleted rows, deferrable; existing steps numbered by `created_at`); `add` sets it; `ListSteps` orders by it; `POST /goals/{id}/steps/reorder` (`reorderSteps`). Tests: new steps go last; reorder; a wrong list 409; another user's goal 404; twice is the same; a line in `test_user_lock.py`; the migration numbers existing steps (up and down). (M)
7. **Contract and docs.** `openapi.json`; `moveTaskToBank`, `updateTask` and `Swap.bankWeek` descriptions; `specs/README.md` row and spec status (built, with the three changes above). Parent repo (own branch and PR): `data-model.md` (`step_position`, a step's three places), `flows.md` (a one-off goal's steps: bank, Later, order; the task sheet's swap across weeks). (S)

## Checkpoints

- After each task: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, the touched tests.
- After task 7: the full suite by a Sonnet agent; then review and the PRs. Then the front end's plan starts (it needs the regenerated `openapi.json`).
