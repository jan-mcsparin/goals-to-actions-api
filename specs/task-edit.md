# Spec: What the task sheet needs from the API

Status: built 2026-12-05; the new column (`tasks.step_position`) approved by Jan 2026-12-04; decisions 1, 2, 5 and 6 settled by Jan 2026-12-05, 3 and 4 as recommended; plan in `../tasks/plan.md`. What changed while building is under As built. Issue: [#72](https://github.com/jan-mcsparin/goals-to-actions-api/issues/72). From the [design review round 1 brief](../../docs/briefs/design-review-round-1.md), part A (and part B's steps). An addition to `tasks-week`, `on-a-day` and `place-waiting`. The front end's [#112](https://github.com/jan-mcsparin/goals-to-actions-web-frontend/issues/112) ([`specs/112-task-sheet.md`](../../web-frontend/specs/112-task-sheet.md)) and #113 (a one-off goal's steps) wait on it.

## Objective

The front end replaces the ⋯ menu with one task sheet: rename, time, day or bank, swap, Not this time or Not doing it, and Delete. Most of it already exists in the API, as separate actions:

| The sheet | Already there |
| --- | --- |
| Rename, time, due date | `updateTask` (title, due date, time of day; sent whole) |
| On a day, in this week | `placeTask`, any task, a fixed-day one within its week |
| On a day in another week | `placeTask`, tasks added by hand only; generated ones stay in their week |
| In the bank | `moveTaskToBank`; never a fixed-day task |
| Swap, same week | `swapTasks` |
| Not this time, Not doing it | `dropTask`, any open task, kept in history |
| Delete | `deleteTask` |
| A waiting step onto a day | `placeTask` (`place-waiting`) |

What's missing is five things: rename and time can't be sent while offline, swap can't reach across weeks, a step can't go to the bank or back to Later, steps have no order of their own, and editing a recurring item overwrites a name changed in the sheet.

References: [`tasks-week`](tasks-week.md) (the queueable writes and their rules), [`on-a-day`](on-a-day.md), [`place-waiting`](place-waiting.md); ADR-010; [`data-model.md`](../../docs/data-model.md) (tasks, task weeks, steps).

## What changes

### 1. `updateTask` becomes queueable

The sheet's Save can rename a task on a train. `updateTask` already states its end result (sent whole), so a repeat changes nothing; it joins the queueable writes (shared decision 14) with decision 15's answers: a 404 for a deleted task, and a **409 for a task that is no longer open** (done, dropped, lapsed), so a late rename doesn't change history.

### 2. Swap across weeks

Jan, 2026-12-04: a task on today or any later day, next week's included once it's open, can be swapped for a task in this week's bank.

- `Swap` gains an optional `bankWeek` (the bank task's week; empty means `week`, so the body only grows, decision 14).
- When `bankWeek` is the current week and `week` is next week: the task goes to next week's bank, and the bank task's row moves into next week on the day, placed by hand, as `placeTask` moves a task across weeks (`on-a-day` decision 1: a change of mind, nothing rolls over).
- Only a task added by hand can move weeks, so a generated bank task (a goal session, a recurring task) in this week's bank can't be swapped into next week (409, "A goal session or a recurring task stays in its own week."). The phone leaves those out of the list.
- Everything `swapTasks` refuses now it still refuses: a fixed-day task swapped out, a day before today, a task that has left the week it was sent from.

### 3. A step can go to the bank, or back to Later

A one-off goal's step (an open task added by hand under a one-off goal) has three places: **On a day**, **In the bank** (this week's), and **Later** (no row: waiting, as an undated step is now).

- **`moveTaskToBank` on a waiting task** gives it a row in the current week's bank, set aside if its goal isn't active, as `place-waiting` does for a day. `week` is not checked for a task with no row (the phone sends the current week).
- **A new action, `POST /tasks/{id}/later`** (`sendTaskLater`), takes a step out of its week: its row in play is deleted, so the week never had it, and the step waits again. Only for a step (409 otherwise: other tasks must be in some week or done), only from an open week, and not once done. Sent again, the step is already waiting and nothing changes. Queueable.
- Any task added by hand could use these; the phone offers Later only on steps.

### 4. Steps keep a hand order

- `tasks` gains `step_position int` (null for every task but a one-off goal's steps). A new step goes last.
- **`POST /goals/{id}/steps/reorder`** (`reorderSteps`) takes every step's id in the new order, like `reorderMilestones`; a list that doesn't match the goal's steps is a 409. It takes the user lock. Not queueable: it needs a connection, as reordering milestones does.
- The goal's page returns steps in that order (done ones included, in place). Existing steps are numbered by when they were made, in the migration.

### 5. Delete stays as it is

The brief offers Delete only on tasks added by hand. That is the phone's choice; the API keeps allowing it on any task, as spec 038 settled (a session made by a mistaken target is still a mistake). Nothing changes here.

### 6. A name changed in the sheet survives an edit to its recurring item

Editing a recurring item (sent whole, so any change) renames every open task of the item (`RenameItemOpenTasks`), which would undo a rename made in the sheet. It changes to the rule goal sessions already follow (`session-names` 4): only open tasks still titled with the item's old name take the new one. Done, dropped and lapsed tasks keep theirs, as now.

## Not in this

- A `day` field on `updateTask` (decision 1).
- Moving a goal session or recurring task to another week, or into next week's bank.
- Anything about Today's order or time sorting.

## The contract

- `updateTask`: description says it's queueable and its 409s.
- `Swap.bankWeek` (optional date).
- `sendTaskLater` (new), `reorderSteps` (new), and the goal page's steps in hand order.
- `moveTaskToBank`: description, a waiting task gets a row.

## Where the code changes

- `app/tasks/rules.py`: `update` (state check, time with no day), `swap` (`bank_week`), `move_to_bank` (no row in play), `later` (new). `app/tasks/models.py`: `Swap.bank_week`. `app/tasks/routes.py`: `send_task_later`.
- `app/recurring_items/rules.py`: pass the item's old name to the rename. `db/queries/tasks.sql`: `RenameItemOpenTasks` also matches the old title.
- `app/milestones/page.py` or `app/tasks/progress.py`: steps in hand order. `app/goals/routes.py`: `reorder_steps`.
- `db/migrations/`: `tasks.step_position`, numbered for existing steps. `db/queries/tasks.sql`: set and read positions, delete a row in play. Then `sqlc generate`.
- `specs/tasks-week.md`: the queueable list gains `updateTask` and `sendTaskLater`. `tests/test_queued_writes.py`, `tests/test_repeats.py`, `tests/test_user_lock.py`.
- Docs in the same PR: `data-model.md` (steps' places and order, `step_position`), `flows.md` (a one-off goal's steps), this map.

## Testing

Through the client: a rename after a task is done is a 409, and on an open task twice is one change; a cross-week swap (bank task by hand → next week's day, the other to next week's bank), refused for a generated bank task and for a week not open; a waiting step to the bank, set aside under a paused goal; a step sent Later from a day and from the bank, refused for a non-step and a done step, twice is once; reorder, a wrong list 409, another user's goal 404; a recurring task renamed by hand keeps its name when the item is edited, while its other open tasks take the new name. Every new write in `test_repeats.py` and `test_queued_writes.py` where queueable.

## Success criteria

- [ ] `updateTask` is safe to queue and refuses a task that's no longer open.
- [ ] A next-week task can be swapped for a by-hand task from this week's bank.
- [ ] A step can be on a day, in this week's bank or Later, and keeps a hand order.
- [ ] A recurring task renamed by hand keeps its name when its item is edited.
- [ ] Ruff, mypy, pytest pass; `openapi.json` regenerated; docs updated.

## Decisions

1, 2, 5 and 6 settled by Jan, 2026-12-05; 3 and 4 taken as recommended when the plan was written.

1. **One `PATCH` that also takes the day** (the issue's first criterion), or keep the separate actions. **Settled: keep them.** The phone's queue already sends place, bank and swap, each with its own rules and 409s, and the sheet's Save can send an edit followed by a place in order. One PATCH would repeat every rule of `place` and `bank` in a second place, and change a body the queue relies on. The issue's first criterion is replaced by this spec's 1.
2. **Swap across weeks for generated bank tasks.** **Settled: refuse** (2), keeping "a session stays in its own week". The alternative lets a session from this week's bank move into next week, where it would no longer count for this week's target.
3. **Next-week task swapped against next week's own bank.** Already works (same week). **Recommended: the phone lists next week's bank first, then this week's by-hand tasks.**
4. **Later deletes the row** rather than closing it with an outcome. **Recommended**, because the row only said where the step was, and nothing reads a step's past weeks. The audit log keeps it.
5. **Delete on generated tasks.** The issue asked the API to refuse it. **Settled: the phone hides it, the API allows it** (What changes, 5), so spec 038's mistaken-target case still works. The issue's criterion is replaced by this.
6. **A recurring task renamed by hand, then its item edited.** **Settled: the hand name stays** (6), as for goal sessions.

## As built

- **No 409 for a time on a task with no day.** A task in the bank can already have one (`addTask` allows it), and the rule would have made the phone send place before edit.
- **No `position` on the steps the goal page returns:** the list comes in hand order, which is all the phone needs.
- **A swap across weeks sent again gives the same answer** (`already_swapped`): after the first, the bank task's row has left `bankWeek`, so the week check alone would have refused it.
- **Later soft-deletes the row** (`DeleteTaskWeek`). `task_weeks_one_per_week` became a unique index over rows not deleted (migration `20261205000000`), so a step sent Later can come back to the same week.
- **`step_position` is unique per goal among steps not dropped or deleted** (a partial unique index; a deferrable constraint would break the bare `on conflict do nothing` that adds generated tasks). A reorder clears the listed steps' positions, then sets them; a list already in order writes nothing. A dropped step's position stays, outside the index.
- **From the review:** `updateTask` takes the user lock, so a check-off arriving at once can't land between its state check and its write. Later also deletes a step's set-aside rows (its goal paused), or resuming the goal would bring it back. `moveTaskToBank` on a paused goal's waiting step, sent again, gives the same answer. `reorderSteps` refuses a goal that isn't one-off.
- **A swap across weeks isn't held to this week's bank and next week's day:** a task you added in next week's bank can swap onto a day this week, as `placeTask` would move it there.
- **`moveTaskToBank` now takes the time zone** (`Today`), for the current week a waiting step goes to.
- **Code:** `app/tasks/rules.py` (`update`, `swap`, `already_swapped`, `check_swap_across`, `move_to_bank`, `bank_waiting`, `later`, `is_step`, `reorder_steps`), `app/tasks/models.py` (`Swap.bank_week`, `StepOrder`), `app/tasks/routes.py` (`send_task_later`), `app/goals/routes.py` (`reorder_steps`), `app/recurring_items/rules.py`; `db/queries/tasks.sql`, `db/queries/task_weeks.sql`; two migrations. Tests: `tests/test_task_moves.py`, `tests/test_step_order.py`, `tests/test_item_edits.py`, `tests/test_queued_writes.py`, `tests/test_repeats.py`, `tests/test_user_lock.py`.
