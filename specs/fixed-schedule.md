# Spec: A fixed-day task carries its item's days

Status: built 2026-12-09 (plan in `../tasks/plan.md`; what changed while building is under As built). Approved the same day, the decision as recommended. Issue: [#93](https://github.com/jan-mcsparin/goals-to-actions-api/issues/93), for front end [#140](https://github.com/jan-mcsparin/goals-to-actions-web-frontend/issues/140). Found in review of [`recurring-days`](recurring-days.md) (#75). The front end's [`specs/140-fixed-day-note.md`](../../web-frontend/specs/140-fixed-day-note.md) waits on it.

## Objective

A fixed-day task's sheet says which day its item comes back on: "Moves this week only; it stays on Thursdays." The task doesn't say what that day is, so the front end guesses it from the day the task is on. That guess is wrong in two cases:

- **A monthly item.** Rent on the 1st reads "it stays on Wednesdays", because the 1st is a Wednesday this month. The 31st, which means the last day of the month, reads the same way.
- **A weekly item placed late.** When an item's day has already passed this week, its task goes on today (`planner.py`, `max(day, days[0])`). On a Wednesday, a Monday item's task then reads "it stays on Wednesdays".

Success: every fixed-day task says which days its item is on. Nothing else about tasks changes.

References: [`recurring-days`](recurring-days.md) (`weekdays`, the 31st), [`task-edit`](task-edit.md) (`fixedDay`), [`tasks-week`](tasks-week.md) (the task as read).

## What changes

1. **`Task.fixedSchedule`, new and optional:** the item's schedule, the same `WeeklySchedule` or `MonthlySchedule` that `RecurringItem.schedule` uses (`{"kind": "weekly", "weekdays": ["monday", "thursday"]}`, `{"kind": "monthly", "dayOfMonth": 31}`). It is set exactly when `fixedDay` is true and empty otherwise: for flexible items, carried-over fixed-day tasks, goal sessions and tasks added by hand. It defaults to empty, so the schema has it as optional and a response kept on the phone from before still reads (decision 1).
2. **The rows:** `GetTaskView`, `ListWeekTasks`, `ListUpcoming` and `ListDatedTasks` add `items.weekdays as item_weekdays, items.day_of_month as item_day_of_month`. `ListSteps`, which has no item, adds the same two as typed nulls, so `TaskRow` keeps one shape. `Task.from_row` builds the schedule with a small `fixed_schedule_of(row)` next to `is_fixed_day`, reusing the weekday names in `recurring_items/models.py`.
3. **`openapi.json` is regenerated.** No route, request or migration changes. Every read and write that returns a `Task` carries the field.

## Not in this

- A flexible item's schedule on its tasks. Nothing needs it.
- Any change to where tasks go, or to `fixedDay`.

## Decisions

1. **The field is the item's schedule, not a single day** (recommended). The issue suggested just the day of the month. But a weekly item can be on several days, and the late-placed case shows the task's own day can't be trusted. Reusing the schedule types means the front end reads it with the helpers it already has (`repeatText`, `weekdaysOf`). The alternative, a narrow `{weekdays?, dayOfMonth?}`, would be a second shape for the same thing.

## Commands, structure, style, boundaries

As in [`README.md`](README.md): `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest`; `sqlc generate` after the query change; `uv run python -m app.openapi` for `openapi.json`. No migration and no new dependency.

## Testing

Through the client against Postgres, on the week read and one write that returns a task (`updateTask`):

- A weekly item on Monday and Thursday: both tasks carry `{"kind": "weekly", "weekdays": ["monday", "thursday"]}`.
- A monthly item on the 31st carries `dayOfMonth: 31`, and one on the 1st `dayOfMonth: 1`.
- A Monday item added on a Wednesday: its task is on today and still carries Monday.
- Empty for a flexible item's task, a goal session, a task added by hand, and a fixed-day task that carried over.
- A step (`ListSteps`) and an upcoming task read with the field empty.
- `test_contract.py` keeps passing; the schema lists `fixedSchedule` as optional.

## Success criteria

- Every `Task` returned has `fixedSchedule`, set exactly when `fixedDay` is true.
- The four checks pass, and `openapi.json` is regenerated and committed.

## As built

- **Which queries:** `ListUpcoming` and `ListDatedTasks` list only tasks added by hand and never join the item, so they add the two columns as typed nulls, with `ListSteps`. `GetTaskView`, `ListWeekTasks` and `ListSteps` read them from the item.
- Tests are in `tests/test_fixed_schedule.py`. The late-placed case is a Monday item whose week opens on the Wednesday after: its task goes on today and still carries Monday.
