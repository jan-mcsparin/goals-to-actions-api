# Spec: Put a waiting step on a day

Status: built 2026-11-30, agreed with Jan the same day (web-frontend #31, open question 1, option a). Issue: [#60](https://github.com/jan-mcsparin/goals-to-actions-api/issues/60). An addition to `tasks-week` and `on-a-day`; no schema change. Needed by web-frontend [#31](https://github.com/jan-mcsparin/goals-to-actions-web-frontend/issues/31) ([`specs/031-one-off-steps.md`](../../web-frontend/specs/031-one-off-steps.md)).

## Objective

A one-off goal's step added with no date waits with no row (`tasks-week`, settled 11). The person pulls it in from the goal's page, but `placeTask` refuses any task with no row in play ("The task isn't in play.", 409). After this, `placeTask` puts a waiting task on the day sent.

## The rule

1. **`placeTask` on an open task added by hand with no row in play** makes a row in the day's week, on that day, placed by hand: the row `addTask` makes for a `day` (`add_row`, as `on-a-day` decision 1). The days allowed are `day_allowed`'s: today on, in the current week or a later one, opened or not. Any other day is a 409, as `placeTask` already answers; a create falls back to the bank, a move doesn't.
2. **`week` in the body is not checked** for a task with no row: there's no row to have left it. The phone sends the current week.
3. **Under a goal that isn't active** (paused on another device while the change was queued), the row is set aside, as `addTask` does, and comes back with the goal (`on-a-day` decision 8: on its day in a week that hasn't opened, in the bank in an open one).
4. **Still refused (409):** a done, dropped or lapsed task (state isn't open); a task not added by hand (a generated one always has its row); a task that already has a row in the day's week (a set-aside one); a day before today or before the current week.
5. **Sent twice:** `already_there` already answers a repeat (the row in play is on that day, placed by hand), so nothing more changes.
6. **Any waiting task, not only steps:** a task due in a later week that hasn't opened also has no row, and is placed the same way. Nothing on the phone offers that yet; the rule doesn't need to tell them apart.

## Scope

**In:** `app/tasks/rules.py` (`place`: the no-row case before `row_in_week`); `app/tasks/models.py` (`Placing` description: a waiting task gets its row); `openapi.json`; tests in `tests/test_task_moves.py` and a case in `tests/test_repeats.py`; this spec and the map (`specs/README.md`, module 17).

**Out:** `moveTaskToBank` and `swapTasks` for a waiting task (still 409; the phone only places); editing a task's due date making a row; anything on the front end.

## Commands

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
uv run python -m app.openapi   # then commit openapi.json
```

## Code style

```python
def place(connection, user_id, task_id, placing, today) -> None:
    owner = lock_user(connection, user_id)
    if already_there(connection, user_id, task_id, placing.day):
        return
    weeks = open_weeks(today, owner.planned_through_week, owner.closed_through_week)
    rows = list(task_weeks.Querier(connection).list_task_weeks(task_id=task_id, user_id=user_id))
    if in_play(rows) is None:
        place_waiting(connection, user_id, task_id, rows, placing.day, today, weeks)
        return
    ...
```

## Testing

In `test_task_moves.py`, through the `client`: a waiting step placed on today, a later day this week, a day next week before it opens, and a day 5 weeks out, each a hand-placed row there and on the week read or Coming up; under a paused goal, set aside and back on resume; refused for a done step, a dropped one, a lapsed one, a day before today, and a week where it has a set-aside row; the audit action is `place task`. `test_repeats.py`: placing a waiting step twice.

## Boundaries

- **Always:** the four checks before the PR; `openapi.json` regenerated.
- **Ask first:** making a row any other way than `placeTask` (a due-date edit, `bank`).
- **Never:** a schema change for this; placing a waiting task for the person.

## Success criteria

- [x] A waiting step placed on an allowed day has a hand-placed row there; the week read and Coming up show it.
- [x] The refusals above are 409; a repeat changes nothing.
- [x] Tests, lint, types and `openapi.json` pass and are committed.

## Open questions

None.

## As built

- **`place_waiting` in `app/tasks/rules.py`,** called from `place` when no row is in play, after `already_there`. It refuses a task that isn't open or wasn't added by hand ("The task isn't in play.", as before), a day `day_allowed` refuses, and a week the task already has a row in. The row is set aside when `work_is_active` says the goal isn't active.
- **An existing test changed:** `test_a_task_not_in_play_cannot_be_placed` refused a waiting task; it's now `test_a_done_task_cannot_be_placed`, as rule 6 intends.
- **`test_repeats.py` gained `MORE_CASES`,** for a write with a second path that needs its own repeat check; `placeTask, a waiting step` is the first.
- **Code:** `app/tasks/rules.py`, `app/tasks/models.py` (`Placing`). Tests: `tests/test_task_moves.py` (the waiting-task section), `tests/test_repeats.py`.
