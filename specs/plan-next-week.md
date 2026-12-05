# Spec: Plan next week on any day

Status: draft, 2026-12-04; decisions 1 and 2 and the two `users` columns settled with Jan the same day; finalised when its plan is written. Issue: [#76](https://github.com/jan-mcsparin/goals-to-actions-api/issues/76). From the brief [plan next week on any day](../../docs/briefs/plan-next-week-any-day.md) and [design review round 1](../../docs/briefs/design-review-round-1.md), part D. Changes ADR-009 (its "Revisited 2026-12-04" section). An addition to `week-turnover`, `planner` and `settings-sync`. The front end's [#118](https://github.com/jan-mcsparin/goals-to-actions-web-frontend/issues/118) ([`specs/118-plan-next-week.md`](../../web-frontend/specs/118-plan-next-week.md)) waits on it.

## Objective

Next week opens at one fixed moment, 6 p.m. on Sunday (`OPENS_AT`, `what_is_due`). After this, the person opens it from Week on any day of the current week; if they never do, it opens when the week starts, or at the time they chose in Settings. A time in the app is a default, never a gate (the brief's principle).

References: [`week-turnover`](week-turnover.md) (opening, closing, wrap-up, the two markers), [`planner`](planner.md), [`settings-sync`](settings-sync.md); ADR-009, ADR-013; [`product-rules.md`](../../docs/product-rules.md) rules 1 and 5; [`flows.md`](../../docs/flows.md), "The week".

## What changes

1. **`POST /weeks/{week}/open` (`planNextWeek`)** opens next week now: the same `open_week` as Sunday's opening (its sessions, recurring tasks and tasks now due; recurring work placed from its Monday), and returns that week's read. Only for the week after the current one (409 for any other week). Sent again, the week is already open and is returned as it is. Not queueable: it needs a connection, as wrap-up does. Audit action `plan next week`.
2. **The Sunday 6 p.m. opening goes.** `what_is_due.open_next` now follows the person's setting:

   | Setting (`planNextWeek`) | Next week opens on its own |
   | --- | --- |
   | `whenWeekStarts` (default) | Never early: it opens as the current week, on the first request on or after its Monday, as an unopened week does now. |
   | `sundayEvening` | Sunday 6 p.m. (today's behaviour) |
   | `saturdayMorning` | Saturday 8 a.m. |
   | `fridayEvening` | Friday 6 p.m. |

   All by the phone's clock, on the first request at or after that moment (no job, as ADR-009).
3. **The setting** is a `users` column, `plan_next_week` (text with a check, default `when_week_starts`), read and set with intensity: `Settings` gains `planNextWeek`, and `PUT /settings/plan-next-week` (`choosePlanNextWeek`) sets it, like `chooseIntensity`.
4. **When it was planned.** `users` gains `next_week_opened_on date`, set when a week opens ahead of its start (by request or by the setting). The week read gains `plannedOn` (that day, for next week only; empty otherwise) for the phone's note "Planned Tuesday."
5. **An open next week stays in step.** What already acts on both open weeks (`weeks_in_play`: a new goal's sessions, a raised or lowered target, a new, changed or turned-on recurring item, pause and resume, a new task's landing) keeps doing so, now for up to six days rather than one evening. No new rule, but each gets a test with next week opened on a Tuesday. Hand placements never move (rule 6).
6. **A target change** takes effect in the current week, and in next week too once it's open (decision 1). `target_week` changes accordingly.
7. **Wrap-up mid-week** (Jan, 2026-12-04: allowed once next week is open). `wrap_up` already allows any day once next week is open. What's new: the old week's remaining days belong to the new current week, so a task put on one lands there and counts for the new week (decision 2a). Nothing from the closed week stays on them or moves to the following week's same day.
8. **Carry-overs still arrive when this week closes**, into next week's bank (ADR-013). Nothing about closing changes.

## Not in this

- Re-planning a week (#77), or the planner placing anything it doesn't place now.
- Counts for a week that hasn't opened (#74).
- Opening any week further ahead than next week.

## The contract

`planNextWeek` (new), `choosePlanNextWeek` (new), `Settings.planNextWeek`, `Week.plannedOn`, and descriptions: `Week.nextWeekOpen` ("Next week has been opened: by the person, or at the time they chose"), `wrapUpWeek` (any day once next week is open).

## Where the code changes

- `app/turnover/rules.py`: `what_is_due` takes the setting; `OPENS_AT` becomes the table in 2; `open_ahead` (new) for the route; `wrap_up` per decision 2. `app/turnover/routes.py`: `plan_next_week`.
- `app/weeks.py`: `target_week` (decision 1); `day_allowed` in `app/tasks/rules.py` if decision 2 goes that way.
- `app/settings/`: the new choice. `app/tasks/week.py` and `models.py`: `plannedOn`.
- `db/migrations/`: `users.plan_next_week`, `users.next_week_opened_on`. `db/queries/users.sql`. Then `sqlc generate`.
- Docs in the same PR: ADR-009 (the revisited section moves from proposed to accepted), `product-rules.md` rules 1 and 5, `flows.md` "The week" (Sunday evening, wrap-up), `data-model.md` (`users`), `week-turnover.md` and `planner.md` As built, this map.

## Testing

Through the client, with the clock pinned: next week opened on a Tuesday holds its recurring work and this week is unchanged; opened again, the same; the week after next is a 409. With the default setting, Sunday 7 p.m. opens nothing and Monday opens the week; each other setting opens at its moment and not a minute before. With next week open from Tuesday: a new goal, a raised and a lowered target, a new recurring item, a pause and a resume each act on both weeks, and a hand-placed task in next week doesn't move. Wrap-up on a Thursday, then decision 2's rule. The setting in `test_repeats.py`; `planNextWeek` too.

## Success criteria

- [ ] Next week can be opened on any day of the current week, and opens on its own only per the setting.
- [ ] An early-opened week follows changes to recurring work without moving anything placed by hand.
- [ ] Wrap-up mid-week works, with decision 2's rule for the leftover days.
- [ ] Ruff, mypy, pytest pass; `openapi.json` regenerated; ADR-009 and docs updated.

## Decisions

1 and 2 settled with Jan, 2026-12-04, as recommended, and the two new `users` columns approved; the rest are recommendations to settle when the plan is written.

1. **A target change once next week is open.** Today it takes effect only from next week once next week is open, "so Sunday night's score doesn't move". With next week open from Tuesday, that would freeze this week's target for days. **Settled: always take effect in the current week** (and next week follows, since the target row is the latest effective one). Lowering the target on Sunday night then does change this week's score; that's the person's choice, not the app's.
2. **The old week's leftover days after a mid-week wrap-up** (Thursday wrap-up; Thursday to Sunday remain). Jan decided they "keep only what the person puts there". Today after a Sunday-night wrap-up the phone's day is in a closed week: it can be ticked late, but nothing can be placed there, and a new task goes to the new week's bank (`day_allowed`: from today on and in the current week or later). Two ways:
   - **a. The new week reaches back. Settled** (Jan: no action should leave the app unusable for a stretch of days). A task put on a leftover day gets a row in the new current week, with its day before that week's Monday. `day_allowed` allows today on once wrapped up; `check_day` and the week read accept days from the wrap-up on. What's done there counts for the new week, as something done on Sunday night already does (data-model: "a task counts for the week of the row it was done in"). It changes the rule "a row's day is in its week" (`data-model.md`), and the front end's day and Week views must show those days.
   - **b. Leftover days take nothing,** as Sunday night now: Today shows the closed day, read-only but tickable, and new tasks go to the new week's bank. No work, but it doesn't do what Jan decided.
3. **Saturday morning's hour.** **Recommended: 8 a.m.** The brief gives no time.
4. **Turning the setting earlier after the moment has passed** (Saturday noon, set to Friday evening). **Recommended: next week opens on the next request**, since the moment is past. That's the setting doing what it says, not the app re-planning.
