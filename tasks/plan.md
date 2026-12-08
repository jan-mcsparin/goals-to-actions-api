# Plan: fixed-day items on several weekdays, or any day of the month (#75 + front end #121, review M10)

Spec: [`specs/recurring-days.md`](../specs/recurring-days.md) (final, decisions settled 2026-12-08).

## Overview

A weekly item takes one to seven weekdays (`weekdays`), each due day its own task; a monthly item takes the 1st to the 31st, falling back to the month's last day. The API changes the contract (`weekday` → `weekdays`), so the front end's form, readback and mock (#121) ship in the same release: the API and front-end PRs merge together.

## Dependency graph

```
migration + sqlc (weekdays smallint[], day_of_month ≤ 31)
  └── models (contract) ── openapi.json ── front end: types, mock, readback, form
  └── due.fixed_days (pure)
        ├── item_slots / expected_item_tasks ── opening a week, later weeks, Coming up
        ├── planner Group: a day per task
        └── rework: match by day (edit)
```

## Decisions made here

- **Slot number = the day's place in the item's weekdays** (Mon+Thu: Monday is 1, Thursday 2). A monthly item keeps slot 1. Existing tasks keep their keys, since a one-day item's only day is slot 1.
- **`fixed_days(schedule, week) -> dict[int, date]`** replaces `fixed_day` everywhere; callers that need one day per task look it up by slot number.
- **Front-end form (#121), proposed:** under **Fixed day**, a choice **Every week · Every month**. Every week shows seven toggle buttons, Mon to Sun, in a group labelled by a visible "On" (the last one on can't be turned off). Every month shows a **Day** select, 1st to 31st, with "In shorter months, the last day." under it when it's the 29th to 31st. Readback: "Every Monday and Thursday", "Every Monday, Wednesday and Friday", all seven "Every day"; monthly 31 "Monthly on the last day", otherwise "Monthly on the 30th". The task sheet keeps "it stays on Thursdays." (true per task: each task has its own day).

## Tasks

### API (`api/`, branch `recurring-days`)

1. **Migration and generated code.** `weekdays smallint[]` filled from `weekday`, `weekday` dropped, the schedule check rewritten (weekly: `cardinality(weekdays) between 1 and 7`, each 1 to 7, `day_of_month` null), `day_of_month` 1 to 31; down as the spec says. Queries take `weekdays`; `sqlc generate`; check the row type is `List[int]` (risk: fallback bitmask). Table test in `tests/test_recurring_items_table.py`: an empty or out-of-range array and day 32 are refused; a migrated row reads back. Callers compile against `weekdays[0]` for now so the suite stays green.
2. **The contract.** `WeeklySchedule.weekdays` (1–7, unique, sorted in week order on the way in), `MonthlySchedule.day_of_month` 1–31, `schedule_from_row`, `StoredSchedule`, descriptions; `openapi.json`. Tests in `tests/test_recurring_items.py`: create and edit with two weekdays and with the 31st; empty, repeated, unknown weekday, day 0 and 32 are 422; out-of-order comes back sorted. `tests/test_repeats.py` and every test body sending `weekday` move to `weekdays` (about 40 lines in 9 files).
3. **Due days (pure).** `due.fixed_days` and `item_slots` make one slot per due day on or after `starts_on`; monthly falls back to the month's last day; `expected_item_tasks` follows. Tests in `tests/test_due.py` as the spec lists.
4. **Opening, placing, later weeks.** `planner.Group` carries a day per task (`fixed_days` by slot number); `turn_of` unchanged; `tasks/dated.py` lists one occurrence per due day; Coming up follows through it. Tests: `tests/test_planner_rule.py` (two fixed days in one group), `tests/test_planner.py` / `tests/test_any_week.py` / `tests/test_coming_up.py` (Mon+Thu opened on Monday and on Wednesday, the past day on today; the 31st on Nov 30; rollover of a missed Monday with Thursday done; no duplicates on a second open).
5. **Edit matches by day.** `rework` takes the slots' days; an own task already on a day still in the schedule keeps that day's slot; an open task on a dropped day moves to a free new day from today on, or is removed (bank first, then latest day); done tasks keep theirs. Tests in `tests/test_rework.py` (pure) and the recurring-edit client tests: Mon+Thu → Thu with Monday done and open; Mon → Mon+Thu midweek; weekly → monthly 31 → flexible.

Checkpoint 1: ruff check, ruff format --check, mypy, pytest by a Sonnet agent; dbmate up and down on the dev database (with a two-day item and one on the 31st).

### Front end (`web-frontend/`, branch `recurring-days`)

6. **Types, mock and readback.** `npm run api:types`; `mockData.ts`, `mockWeek.fixedDayIn` → the days of a week (one task per day, last-day fallback); `domain/recurring.ts` `repeatText` as above, and reads a kept response's old `weekday` as `[weekday]` (decision 4). Tests: `recurring.test.ts`, `mockWeek.test.ts`, `client.test.ts`.
7. **The form and edit sheet.** `domain/add.ts`: the draft keeps `fixedKind`, `weekdays` and `dayOfMonth` in place of one option string; `recurringInput`, `recurringDraftOf`, `recurringEditInput`. `RecurringForm.tsx` as proposed above, every control labelled (#122 guard). Tests: `add.test.ts`, `RecurringForm` / `AddSheet` / `RecurringEditSheet` tests (pick Mon and Thu, save sends both; the last day can't be turned off; the 31st; editing a two-day item shows both on).

### Docs (parent repo, branch `recurring-days-docs`)

8. `data-model.md` (`recurring_items`), flow 3 in `flows.md` (adding one, the readback), `screens/README.md` (the Recurring form, Edit recurring item), `checks/04-recurring.md` (a two-day item and one on the 31st: created, placed, edited, rolled over), the brief's Built line. API: this spec's map row says Built.

Checkpoint 2: both repos' checks (pytest etc.; `npm test`, lint, tsc, build) by a Sonnet agent; a live check on the real API as a verification user at iPhone width: add "Verification: Stretch" on two weekdays and "Verification: Rent" on the 31st, see them on Week this week and in a later week, edit to one day, delete both.

Then review, and the PRs: "Closes #75" (API), "Closes #121" (front end), docs referencing both. Merged together.

## Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| sqlc-gen-python types `smallint[]` badly | Med | Task 1 checks it first; fall back to a bitmask `smallint` |
| Rekeying on an edit collides with a done task's slot | Med | `rework` already rekeys around taken slots; task 5 tests done and open |
| API merged without the front end: forms send `weekday` (422), rows read "Every undefined" | High | Both PRs merge together; the front end's real-API test (`realPlan.test.ts`) uses the new shape |
| A kept `listRecurringItems` response in the old shape | Low | Task 6 reads it as one day |

## Open question

- The form above (Every week · Every month, seven day toggles, a 1st–31st select): OK, or do you want another layout?
