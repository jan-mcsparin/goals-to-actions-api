# Spec: Fixed-day items on several weekdays, or any day of the month

Status: final, 2026-12-08; decisions settled with Jan the same day; plan in `../tasks/plan.md`. Issue: [#75](https://github.com/jan-mcsparin/goals-to-actions-api/issues/75). From the [design review round 1 brief](../../docs/briefs/design-review-round-1.md), table F (M10). An addition to `recurring-items`, `week-turnover`, `planner` and `recurring-edit`. The front end's [#121](https://github.com/jan-mcsparin/goals-to-actions-web-frontend/issues/121) (the form, the edit sheet, the wording) follows it.

## Objective

A fixed-day item happens on one weekday or on one date from the 1st to the 28th. People need "Mon and Thu" (one item, not two named alike) and "on the last day of the month", which the 28th can't say. Success: both can be set up, each due day gets its own task on that day, and every item made before keeps working unchanged.

References: [`recurring-items`](recurring-items.md) (the schedule), [`planner`](planner.md) (fixed days placed first), [`recurring-edit`](recurring-edit.md) (`rework`), [`any-week`](any-week.md) (a later week's fixed days and expected counts); [`data-model.md`](../../docs/data-model.md) (`recurring_items`), flow 3 in [`flows.md`](../../docs/flows.md).

## What changes

1. **Weekly takes one to seven weekdays.** `WeeklySchedule.weekday` becomes `weekdays`: a list of weekdays, at least one, no repeats, sent back in week order (Monday first) whatever order they came in (decision 1).
2. **Monthly takes any day, 1 to 31.** In a month too short for it, the day is the month's last: the 31st is Apr 30 and Feb 28 (29 in a leap year), the 30th is Feb 28. So the 31st means "the last day of the month". Nothing is stored for this: the month's length is worked out when a week is read or opened (`calendar.monthrange`). `MonthlySchedule.dayOfMonth` stays an integer (decision 2).
3. **Each due day is its own task.** A week of a "Mon and Thu" item has two tasks, slot `(week, 1)` on Monday and `(week, 2)` on Thursday: a day's slot number is its place in the item's weekdays. Each is placed, rolls over, is asked "Still matter?" and is checked off on its own, as a single fixed-day task is now. A day before the item's start date has no task; the others keep their numbers.
4. **Placing is unchanged per task.** A task's day is its slot's day; a day already past when the week opens goes on the first usable day, as now (`max(day, days[0])`). The planner's `Group` carries a day per task instead of one `fixed_day`.
5. **A later week, Coming up and the expected counts** list and count one occurrence per due day (`tasks/dated.py`, `expected_item_tasks`).
6. **An edit** follows the new days in this week and next (once open), by `recurring-edit`'s rules, per day: a task already on a day that's still in the schedule keeps that day; an open task on a day that's gone moves to a new day from today on, or is removed if there are more tasks than days, the bank first, then the latest day; a done task stays as it is (decision 3). Moving from weekly to monthly or flexible and back works as now.
7. **Every existing item keeps working:** a migration turns each `weekday` into a one-day `weekdays`. Monthly rows don't change.

## Not in this

- Several dates a month ("1st and 15th"), "every N weeks", a weekday of the month ("first Monday"), yearly. `data-model.md`'s "Not yet offered" keeps listing them.
- The front end: the form, the edit sheet, the readback ("Every Monday and Thursday", "Monthly on the last day" for the 31st), the task sheet's "It stays on Mondays and Thursdays." and its kept responses are #121.

## Where the code changes

- `db/migrations/<new>_recurring_days.sql`: add `weekdays smallint[]` (each 1 to 7, one to seven of them), fill it from `weekday`, drop `weekday`; widen `day_of_month`'s check to 1 to 31. Down: `weekday` from each item's first weekday, and days after the 28th set to the 28th. `db/schema.sql` rewritten by dbmate.
- `db/queries/recurring_items.sql`, `db/queries/planner.sql`: `weekdays` for `weekday`; `sqlc generate`.
- `app/recurring_items/models.py`: `WeeklySchedule.weekdays`, `MonthlySchedule.day_of_month` up to 31, `schedule_from_row`, `StoredSchedule`; descriptions.
- `app/turnover/due.py`: `ItemSchedule.weekdays`; `fixed_day` becomes `fixed_days(schedule, week) -> dict[int, date]` (slot number to day); a monthly day past the month's end is its last day; `item_slots` makes one slot per due day; `expected_item_tasks` follows.
- `app/planner.py`, `app/turnover/rules.py`, `app/turnover/rework.py`, `app/turnover/endings.py`, `app/tasks/dated.py`: callers of `fixed_day` take the per-slot days.
- `openapi.json` regenerated.
- Docs in the same work (parent repo): `data-model.md` (`recurring_items`: weekdays, days to the 31st), flow 3 in `flows.md` (adding one; the readback), `checks/04-recurring.md` (a two-day item and one on the 31st placed and rolled over), the brief's Built line, this map.

## Testing

- `due.py`, no database: `fixed_days` for one, two and seven weekdays; the 31st, 30th and 29th in 28-, 29-, 30- and 31-day months, and in a week spanning a month end; a start date midweek drops the earlier days and keeps the numbers.
- Model: weekdays empty, repeated or unknown are 422; out-of-order weekdays come back in week order; `dayOfMonth` 0 and 32 are 422; 31 round-trips.
- Through the client: opening a week makes one task per due day on its day, again on the second open (no duplicates); a past day goes on today; a missed Monday task rolls over while Thursday's is done; a later week's occurrences and expected counts list both days; Coming up likewise; an item on the 31st lands on Nov 30, Dec 31 and Feb 28 (Feb 29 in a leap year); one on the 30th lands on Feb 28 and Mar 30.
- Edit: Mon+Thu → Thu only, with Monday done and with Monday open; Mon → Mon+Thu midweek (Thursday's task made if Thursday is today or later); weekly → monthly on the 31st → flexible.
- Migration: a row with `weekday` 2 reads as `["tuesday"]` after it; the down migration runs on a database holding a two-day item and one on the 31st.
- `tests/test_repeats.py` and `tests/test_contract.py` keep passing with the new shape.

## Success criteria

- [ ] A fixed-day item can be set to several weekdays, or any day of the month up to the 31st (the last day in shorter months), created and edited.
- [ ] The planner makes and places one task per due day; rollover, "Still matter?", later weeks, Coming up and expected counts follow.
- [ ] Items made before keep their day; the migration's up and down run.
- [ ] Ruff, ruff format, mypy and pytest pass; `openapi.json`, `data-model.md`, flow 3 and the checks are updated.

## Decisions

All settled with Jan, 2026-12-08: 1, 3 and 4 as recommended.

1. **Contract shape: replace `weekday` with `weekdays`.** Recommended. Creating and editing a recurring item aren't queued (rule 14 covers only queueable writes), so nothing on the phone resends an old body; the front end regenerates its types in #121. The alternative, keeping `weekday` and adding `weekdays`, leaves two fields that can disagree. **Settled.**
2. **Days 29 to 31 fall back to the month's last day.** Settled with Jan, 2026-12-08, in place of a separate "last day" choice: one number, no new column, and the 31st reads as "the last day". The cost is that "the 31st" and "the last day" are the same choice, which is what people mean by it.
3. **An edit that drops a day matches tasks by day.** Recommended (6). Today `rework` keeps tasks in the order done, by hand, earliest day, and moves the survivor to the one fixed day; with several days that would move Monday's open task to Thursday and remove Thursday's own. Matching by day leaves Thursday's task alone and removes Monday's if it's open. **Settled.**
4. **Kept responses on the phone.** A stored `listRecurringItems` response in the old shape (`weekday`) would be read by the new code before the fresh read lands. Recommended: #121 reads a one-weekday schedule from a kept response as `weekdays: [weekday]` in one place (`domain/recurring.ts`), and drops that line once the release is out. Settled in #121's plan; listed here so the API side doesn't need to send both. **Settled.**

## Risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| sqlc's Python plugin and an array column (`smallint[]`) | Med: it may type it badly | First task of the plan: add the column and generate; fall back to a `weekdays` bitmask `smallint` (1 to 127) if it can't |
| Slot numbers change when an edit changes the days | Med: a rekey could collide with a done task's slot | `rework` already rekeys around taken slots; the edit tests cover done and open tasks |
| Front end on an old build reads the new shape | Low: one user, the front end ships with it | Merge the API and #121 together |
