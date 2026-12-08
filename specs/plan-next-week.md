# Spec: Plan next week on any day

Status: built 2026-12-07 (plan in `../tasks/plan.md`; what changed while building is under As built). Drafted 2026-12-04; decisions 1 and 2 and the two `users` columns settled with Jan the same day. Checked against the code 2026-12-07 (after `task-edit` and `milestone-order`): decisions 1 and 2 made concrete, decisions 3 to 7 settled with Jan the same day (Saturday at 7 a.m.), and a third `users` column, `wrapped_up_on`, approved; finalised when its plan is written. Issue: [#76](https://github.com/jan-mcsparin/goals-to-actions-api/issues/76). From the brief [plan next week on any day](../../docs/briefs/plan-next-week-any-day.md) and [design review round 1](../../docs/briefs/design-review-round-1.md), part D. Changes ADR-009 (its "Revisited 2026-12-04" section). An addition to `week-turnover`, `planner` and `settings-sync`. The front end's [#118](https://github.com/jan-mcsparin/goals-to-actions-web-frontend/issues/118) ([`specs/118-plan-next-week.md`](../../web-frontend/specs/118-plan-next-week.md)) waits on it.

## Objective

Next week opens at one fixed moment, 6 p.m. on Sunday (`OPENS_AT`, `what_is_due`). After this, the person opens it from Week on any day of the current week; if they never do, it opens when the week starts, or at the time they chose in Settings. A time in the app is a default, never a gate (the brief's principle).

References: [`week-turnover`](week-turnover.md) (opening, closing, wrap-up, the two markers), [`planner`](planner.md), [`settings-sync`](settings-sync.md); ADR-009, ADR-013; [`product-rules.md`](../../docs/product-rules.md) rules 1 and 5; [`flows.md`](../../docs/flows.md), "The week".

## What changes

1. **`POST /weeks/{week}/open` (`planNextWeek`)** opens next week now: the same `open_week` as Sunday's opening (its sessions, recurring tasks and tasks now due; recurring work placed from its Monday), and returns that week's read. Only for the week after the current one (409 for any other week). Sent again, the week is already open and is returned as it is. Not queueable: it needs a connection, as wrap-up does. Audit action `plan next week`. After a mid-week wrap-up the current week is the new one, so "next week" is the one after it (decision 7).
2. **The Sunday 6 p.m. opening goes.** `what_is_due.open_next` now follows the person's setting:

   | Setting (`planNextWeek`) | Next week opens on its own |
   | --- | --- |
   | `whenWeekStarts` (default) | Never early: it opens as the current week, on the first request on or after its Monday, as an unopened week does now. |
   | `sundayEvening` | Sunday 6 p.m. (today's behaviour) |
   | `saturdayMorning` | Saturday 7 a.m. |
   | `fridayEvening` | Friday 6 p.m. |

   All by the phone's clock, on the first request at or after that moment (no job, as ADR-009).
3. **The setting** is a `users` column, `plan_next_week` (text with a check, default `when_week_starts`), read and set with intensity: `Settings` gains `planNextWeek`, and `PUT /settings/plan-next-week` (`setPlanNextWeek`) sets it, like `setIntensity`. Written only when it changes, so a repeat leaves no trace.
4. **When it was planned.** `users` gains `next_week_opened_on date`, set when a week opens ahead of its start (by request or by the setting). The week read gains `plannedOn` (that day, for next week only; empty otherwise) for the phone's note "Planned Tuesday."
5. **An open next week stays in step.** What already acts on both open weeks (`weeks_in_play`: a new goal's sessions, a new, changed or turned-on recurring item, pause and resume, a new task's landing) keeps doing so, now for up to six days rather than one evening. Each gets a test with next week opened on a Tuesday. Hand placements never move (rule 6).
6. **A target change** takes effect in the current week, and in next week too once it's open (decision 1). Today `set_weekly_target` trims and renames only the target week, and a target row dated next week (set on a Sunday evening under the old rule) would outlast a later change. After this:
   - `target_week` returns the current week always (it may go, and callers use `open_weeks(...).current`).
   - Setting a target removes the goal's target rows dated after the current week, so every open week reads the new one.
   - Trim and rename run for each week in play, as fill already does.
7. **Wrap-up mid-week** (Jan, 2026-12-04: allowed once next week is open). `wrap_up` already allows any day once next week is open. What's new is the old week's remaining days (decision 2a):
   - `day_allowed` and `check_day` accept a day from today on that falls in the week just closed, for a row in the new current week.
   - The week read of the current week covers those days too: `days` starts at the wrap-up day, and check-ins, deadlines and quitting days on them come with it (decision 5).
   - The planner never places on them: `place` keeps to Monday–Sunday of the row's week.
   - Nothing from the closed week stays on them or moves to the following week's same day; its undone rows roll over or lapse as at any close.
8. **Carry-overs still arrive when this week closes**, into next week's bank (ADR-013). Nothing about closing changes.

## Not in this

- Re-planning a week (#77), or the planner placing anything it doesn't place now.
- Counts for a week that hasn't opened (#74).
- Opening any week further ahead than next week.
- The planner's double placement when a week opens mid-week (design review C1).

## The contract

`planNextWeek` (new), `setPlanNextWeek` (new), `Settings.planNextWeek`, `Week.plannedOn`, and descriptions: `Week.nextWeekOpen` ("Next week has been opened: by the person, or at the time they chose"), `Week.days` (from the wrap-up day after a mid-week wrap-up), `wrapUpWeek` (any day once next week is open), `setWeeklyTarget` (this week, and next week once open). All additions; no field changes meaning for a week without a mid-week wrap-up.

## Where the code changes

- `app/turnover/rules.py`: `what_is_due` takes the setting; `OPENS_AT` becomes the table in 2; `open_ahead` (new) for the route; `wrap_up` records the day (decision 5). `app/turnover/routes.py`: `plan_next_week`.
- `app/weeks.py`: `target_week` (6). `app/goals/rules.py`: `set_weekly_target` over both weeks. `db/queries/weekly_targets.sql`: remove rows dated after a week.
- `app/tasks/rules.py`: `day_allowed`, `check_day` (7).
- `app/settings/`: the new choice. `app/tasks/week.py` and `models.py`: `plannedOn`, `days` from the wrap-up day, dated things on the leftover days.
- `db/migrations/`: `users.plan_next_week`, `users.next_week_opened_on` `users.wrapped_up_on` (decision 5). `db/queries/users.sql`. Then `sqlc generate`.
- Docs in the same work (parent repo PR): ADR-009 (the revisited section moves from proposed to accepted), `product-rules.md` rules 1 and 5, `flows.md` "The week" (Sunday evening, wrap-up), `data-model.md` (`users`; "a row's day is in its week" gains its exception), `week-turnover.md` and `planner.md` As built, this map.

## Commands

The four checks in `CLAUDE.md` (`uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest`); `bin/dbmate up` and `bin/dbmate --test up` after the migration; `sqlc generate`; `uv run python -m app.openapi`.

## Testing

Through the client, with the clock pinned:

- Next week opened on a Tuesday holds its recurring work and this week is unchanged; opened again, the same; the week after next is a 409, and so is this week.
- With the default setting, Sunday 7 p.m. opens nothing and Monday opens the week; each other setting opens at its moment and not a minute before. Set earlier after its moment, the next request opens it (decision 4).
- With next week open from Tuesday: a new goal, a raised and a lowered target (both weeks trimmed and renamed; a next-week target row from before is gone), a new recurring item, a pause and a resume each act on both weeks, and a hand-placed task in next week doesn't move.
- Wrap-up on a Thursday: a task put on Friday lands in the new week's row and counts there; Wednesday is refused; the read's `days` start on Thursday and carry Friday's check-in; a new recurring item isn't placed on Friday; on the new Monday, nothing reopens. `planNextWeek` then opens the week after.
- `setPlanNextWeek` and `planNextWeek` in `test_repeats.py`; `planNextWeek` and the target change in `test_user_lock.py`.

## Success criteria

- [ ] Next week can be opened on any day of the current week, and opens on its own only per the setting.
- [ ] An early-opened week follows changes to recurring work and targets without moving anything placed by hand.
- [ ] Wrap-up mid-week works, and the leftover days take tasks that count for the new week.
- [ ] Ruff, mypy, pytest pass; `openapi.json` regenerated; ADR-009 and docs updated.

## Boundaries

As the map's: ask before any further `users` column or dependency; never a planner write to a hand-placed task, or to today after a week's first placement.

## Decisions

1 and 2 settled with Jan, 2026-12-04, and the two new `users` columns approved; 3 to 7 settled with Jan, 2026-12-07, and `wrapped_up_on` approved.

1. **A target change once next week is open.** **Settled: always take effect in the current week** (and next week follows). Lowering the target on Sunday night then does change this week's score; that's the person's choice, not the app's. How: 6 above.
2. **The old week's leftover days after a mid-week wrap-up.** **Settled: (a) the new week reaches back** (Jan: no action should leave the app unusable for a stretch of days). A task put on a leftover day gets a row in the new current week, with its day before that week's Monday, and counts there. It changes the rule "a row's day is in its week" (`data-model.md`). How: 7 above. (b), leftover days take nothing as Sunday night does now, was turned down.
3. **Saturday morning's hour.** **Settled: 7 a.m.** The brief gives no time.
4. **Turning the setting earlier after the moment has passed** (Saturday noon, set to Friday evening). **Settled: next week opens on the next request**, since the moment is past. That's the setting doing what it says, not the app re-planning.
5. **Knowing the wrap-up day.** The front end's spec has the day list start at the wrap-up day, and by Saturday a Thursday wrap-up can't be told from today. **Settled: a third `users` column, `wrapped_up_on date`**, set by a wrap-up before the week's Sunday, read only while the current week's Monday is after it. The other way, starting `days` at today or the earliest planned day, drops a leftover day that holds only a ticked task or a check-in.
6. **The leftover days' dated things** (check-ins, deadlines, quitting days, `nextUp`). Today they belong to the closed week's read, but the phone draws Today from the current week's document (ADR-010). **Settled: the current week's read covers the leftover days for all of them,** so Today on Friday is whole from one document.
7. **Planning the week after a mid-week wrap-up.** After a Thursday wrap-up, "next week" is the week after the new current one, ten days out. **Settled: allowed**, as the rule says "any day of the current week". The setting's moments count from the new current week too.

## As built

- **The route is `setPlanNextWeek`,** not `choosePlanNextWeek`: the API's intensity write is `setIntensity` (`chooseIntensity` is the front end's hook). The front end's client can keep its own name.
- **The opening moments are a table in `app/turnover/due.py`** (`OPENS_EARLY`, `next_week_opens_at`); `OPENS_AT` is gone. `catch_up` sets `next_week_opened_on` when it opens next week early.
- **A second migration** widens `task_weeks_day_in_week` to a day up to a week before the row's Monday, since the database held decision 2a's old rule too.
- **One rule for a day's week:** `OpenWeeks.week_for(day)` is the day's own week or the current one, whichever is later. `day_allowed` is now only "from today on"; every place, swap, move and add goes through `week_for`. A waiting step checked off goes through `week_done_in` instead: the new week only for a day from the wrap-up day on, otherwise its own week, since a late check-off can be dated weeks back (found in review).
- **The read's first day** is `first_day` in `app/tasks/week.py`: Monday, the wrap-up day when it was in the week before (`leftover_from` in `app/weeks.py`), or an earlier row's day once a later wrap-up has replaced `wrapped_up_on`. `days`, check-ins, deadlines and quitting days start there; a closed week still reads Monday to Sunday.
- **`target_week` is gone.** `create` and `setWeeklyTarget` use the current week; the target answer's `sessionsThisWeek` counts this week. A goal made on Sunday evening now gets one session that day (Sunday) as well as next week's full target.
- **Existing tests written for the Sunday opening** opt into `sundayEvening` with the `sunday_opening` fixture (`pytestmark` in 11 modules). Tests that encoded the old target rule and the "added to today after a wrap-up goes to the bank" rule were changed to the new ones.
- **For the front end (#118):** the "From next week: …" line on a goal (`domain/aspiration.ts`) can no longer happen, since a target's `effectiveFrom` is never after this week.
