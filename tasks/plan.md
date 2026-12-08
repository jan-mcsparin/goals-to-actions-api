# Implementation Plan: Plan next week on any day (#76)

Spec: [`specs/plan-next-week.md`](../specs/plan-next-week.md). Tasks: [`todo.md`](todo.md). (Plans for earlier specs are in git history.)

## Overview

Next week stops opening at 6 p.m. on Sunday. The person opens it with `planNextWeek` on any day; otherwise it opens when the week starts, or at the moment their new setting names. A target change reaches both open weeks. A wrap-up on any day once next week is open leaves the old week's remaining days usable: a task put there belongs to the new current week, and the week read covers those days.

One PR in the API, branch `plan-next-week`, "Part of #76" until the docs land, then "Closes #76". One migration (three `users` columns). A parent-repo PR for ADR-009, `product-rules.md`, `flows.md`, `data-model.md` and the brief's status line. The front end's #118 follows, with the regenerated `openapi.json`.

## Architecture decisions

- **One migration up front** adds `plan_next_week` (text, check, default `when_week_starts`), `next_week_opened_on date` and `wrapped_up_on date` to `users`, with their setters in `db/queries/users.sql`. Later tasks only use them.
- **The opening moments are a pure table** in `app/turnover/due.py`: setting → `(days after Monday, time)` or none. `what_is_due` reads it; `OPENS_AT` goes. Tested on its own, as `test_due.py` does now.
- **`open_ahead(connection, user_id, week, today)`** in `turnover/rules.py`: lock, 409 unless `week == current + 1`, `open_week` if not yet open, set `next_week_opened_on`. `catch_up`'s early opening sets the same column; a week opening as the current one doesn't.
- **Existing tests that rely on Sunday-evening opening opt into `sundayEvening`** through a fixture (`sunday_opening`, setting the column on the fixed user), rather than each being rewritten to call `planNextWeek`. About 17 files; it keeps them testing the same thing, and that setting stays covered. New tests cover the default.
- **Target changes:** `target_week` goes; `set_weekly_target` sets the row from the current week, removes the goal's rows dated after it (new query `RemoveLaterWeeklyTargets`, soft delete), then renames and trims in each week in play. `create` uses the current week too.
- **Leftover days** are the days from `wrapped_up_on` through the old Sunday while the current week's Monday is after them. One pure helper in `app/weeks.py`, `leftover_days(current, wrapped_up_on)`, used by `day_allowed`/`check_day` and the week read. `wrap_up` sets `wrapped_up_on` only when it runs before the week's Sunday ends (Sunday-night wrap-ups get it too: their Sunday is a leftover day, which is decision 2a's point).
- **The planner is untouched**; `place` already keeps to Monday–Sunday. A test pins it.

## Tasks

1. **The three `users` columns.** Migration, `bin/dbmate up`, `bin/dbmate --test up`, queries `SetPlanNextWeek`, `SetNextWeekOpenedOn`, `SetWrappedUpOn`, `RemoveLaterWeeklyTargets`; `sqlc generate`. Test in `test_users_table.py`: defaults, the check refuses another value. (S)
2. **`planNextWeek`.** `open_ahead`, `POST /weeks/{week}/open` (`plan_next_week`, `NOT_ALLOWED`, audit "plan next week"), `Week.plannedOn`. Tests in a new `tests/test_plan_next_week.py`: Tuesday opening holds next week's recurring work, this week unchanged; twice returns the same; this week and the week after next are 409; `plannedOn` is Tuesday on next week only. Cases in `test_repeats.py`, `test_user_lock.py`. (M)
3. **The setting, read and set.** `Settings.planNextWeek`, `PUT /settings/plan-next-week` (`choose_plan_next_week`), `rules.set_plan_next_week` writing only on change. Tests in `test_settings.py`; a case in `test_repeats.py`. (S)
4. **Opening follows the setting.** The table in `due.py`; `what_is_due` takes it; `OPENS_AT` goes; `catch_up` sets `next_week_opened_on` for an early opening. The `sunday_opening` fixture, and the existing Sunday-evening tests use it. Tests: default opens nothing Sunday 7 p.m., opens Monday; each setting opens at its moment and not a minute before (Friday 6 p.m., Saturday 7 a.m., Sunday 6 p.m.); set earlier after its moment, the next request opens it. (M–L by test churn, small in code)
5. **A target change reaches both weeks.** As above. Tests in `test_goal_sessions.py` / `test_session_names.py`: with next week open from Tuesday, raised and lowered targets trim, fill and rename both weeks; a next-week row from a Sunday-evening change is gone; the response's count is this week's. Existing tests that expected "from next week once open" are changed to the new rule. (M)
6. **Both weeks stay in step.** Tests only, unless one fails: with next week opened on Tuesday, a new goal, a new and an edited recurring item, a pause and a resume act on both weeks; a hand-placed task in next week stays. (S)
7. **Placing on leftover days.** `wrap_up` sets `wrapped_up_on`; `leftover_days`; `day_allowed` and `check_day` accept them for a current-week row. Tests in `test_wrap_up.py`: Thursday wrap-up, a task placed on Friday gets a new-week row with Friday's day and counts for the new week; Wednesday refused; a new recurring item isn't placed on Friday; Monday's catch-up does nothing; `planNextWeek` opens the week after. The test that a task added to today goes to the bank is changed: "On today" now lands on today. (M)
8. **The week read covers leftover days.** `day_marks` starts at the first leftover day; check-ins, deadlines and quitting days on those days come with the current week. Tests in `test_week_read.py` (Friday check-in and quitting day, ticked task on Thursday read back on Saturday) and `test_any_week.py` (the closed week's read unchanged). (M)
9. **Contract and docs.** `uv run python -m app.openapi`; descriptions (`nextWeekOpen`, `days`, `wrapUpWeek`, `setWeeklyTarget`). `specs/plan-next-week.md` status and As built, `week-turnover.md` and `planner.md` As built notes, `specs/README.md` row 20, `CLAUDE.md` (`weeks.py` line: `target_week` gone, `leftover_days`). Parent repo (own branch and PR): ADR-009 revisited section accepted, `product-rules.md` rules 1 and 5, `flows.md` "The week", `data-model.md` (`users`, the row-day exception), the brief's status line. (S)

## Checkpoints

- After each task: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, the touched tests.
- After task 4: the full suite, since the default opening changes under every test that crosses a Sunday.
- After task 8: the full suite by a Sonnet agent; then review and the PRs. Then the front end's #118 is planned against the new `openapi.json`.

## Risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Many tests assume Sunday-evening opening | Med | The `sunday_opening` fixture; full suite after task 4 |
| A row's day before its week's Monday breaks a read that assumes days fall in their week (fullness by day, Coming up, any-week, `nextUp`) | Med | `leftover_days` in one place; reads checked in task 8's tests and the full suite |
| The founder's account switches from Sunday-evening opening to "when the week starts" on deploy | Low | It's the agreed default; the setting brings Sunday back |
| A queued plan edit from before a wrap-up names a leftover day in the old week | Low | Unchanged: the old week is closed, so it's a 409 and the phone drops it |

## Open questions

None. Two small calls for your OK: existing Sunday tests opt into `sundayEvening` via a fixture instead of being rewritten, and a Sunday-night wrap-up also sets `wrapped_up_on`, so the rest of that Sunday can take tasks.
