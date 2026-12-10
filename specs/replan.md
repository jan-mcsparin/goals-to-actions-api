# Spec: Re-plan a week on request, with undo

Status: built 2026-12-09 (plan in `../tasks/plan.md`; what changed while building is under As built). Approved the same day, all five decisions as written (1 settled with Jan, 2 to 5 as recommended). Issue: [#77](https://github.com/jan-mcsparin/goals-to-actions-api/issues/77). From [design review round 1](../../docs/briefs/design-review-round-1.md), part E; screens `e1`, `e2` in `docs/screens/round-1/`. Amends ADR-013. An addition to `planner` and `plan-next-week`. The front end's [#123](https://github.com/jan-mcsparin/goals-to-actions-web-frontend/issues/123) ([`specs/123-replan.md`](../../web-frontend/specs/123-replan.md)) waits on it.

## Objective

Plans change. When they do, the person can ask the app to place its own recurring work again over the days left. The app runs the same placement a week's opening uses. It never re-plans by itself, and nothing placed by hand moves.

References: [`planner`](planner.md) (`place`, `place_new_work`, the order), [`plan-next-week`](plan-next-week.md) (`OpenWeeks.week_for`, leftover days), [`task-edit`](task-edit.md) (what counts as placed by hand); ADR-009, ADR-013; [`product-rules.md`](../../docs/product-rules.md) rules 2 and 6.

## What changes

1. **`POST /weeks/{week}/replan` (`replanWeek`)**, body `{ includeToday: boolean }`. It works on:
   - **the current week**, from tomorrow, or from today with `includeToday`. Never before the week's first day: Monday, or after a mid-week wrap-up the first of the days it left, which re-plan may use (#95). On Sunday without `includeToday`, there are no days, so nothing moves.
   - **next week once it's open**, all of it from its Monday (`includeToday` is ignored).
   - Any other week, or next week before it opens: 409.

   It needs a connection (not queueable), like `planNextWeek`. Audit action `re-plan week`.
2. **What can move** (the *candidates*): the week's rows with no outcome and not placed by hand, whose task is generated (a goal session or a flexible recurring task), not fixed-day and not carried over (`carried_over = 0`, so a flexible task carrying inside its period stays in the bank, as at opening). Of those, the rows on a day from the first day on, **and those in the bank** (decision 1).
3. **What stays:** anything placed by hand, fixed-day tasks, done tasks, carry-overs, tasks added by hand (steps included), set-aside rows, and every row on a day before the first day. Nothing lapsed comes back. Re-plan makes and deletes no tasks.
4. **How they're placed:** the planner's own rule, unchanged (product rule 2 and C1's "one per source per day"). The candidates are lifted, so a day's load is everything except them, and `place` runs from the first day with the planner's order. A group with other rows this week (past days, today when it isn't included, or a session moved by hand) takes the lightest free days (`beside`); one with none is spread (`spread`), as at opening. The placement is worked out in pure code first, then written only where it differs from the row's day.
5. **Re-plan never sends a task to the bank.** A candidate on a day that finds no day keeps its own. A candidate in the bank that finds no day stays there.
6. **The answer** is `Replanned`: `{ week: Week, moves: Move[] }`, where `Move` is `{ taskId, from: date | null, to: date }`. Only rows whose day changed are listed, so the phone's "2 tasks moved" is `moves.length`. Sent again with nothing changed, the same rule finds the same days and `moves` is empty ("Nothing needed to move.").
7. **`POST /weeks/{week}/replan/undo` (`undoReplan`)**, body `{ moves: Move[] }` as `replanWeek` returned them. It puts each row back on `from` (or in the bank) only if the row is still on `to`, has no outcome and isn't placed by hand, and `from` is today or later. Anything changed since then stays as it is. It returns the `Week`. It's not queueable. Sent twice, the second send finds nothing on `to` and changes nothing. Audit action `undo re-plan`. No new table: the phone holds the moves while its toast shows (decision 2).

## Not in this

- Placing tasks added by hand, one-off goal steps or carry-overs (decision 1). That waits for smarter scheduling, if it ever comes: a "suggest a plan" that ADR-013 leaves room for.
- Any new placement rule, or a fix for the planner's double placement when a week opens mid-week (design review C1).
- Re-planning on its own, or suggesting it.
- Undo after the toast has gone, or undo of more than the last re-plan.

## The contract

New: `replanWeek`, `undoReplan`, `ReplanRequest` (`includeToday`), `Replanned`, `Move`, `UndoReplanRequest`. No field changes meaning. Then `uv run python -m app.openapi`, and the front end regenerates its types.

## Where the code changes

- `app/planner.py`: `replan(week, first_day, load, groups, candidates) -> list[Move]`. It's pure: it reuses `place` and `groups_of`, and drops the placements that leave a row where it is. `replan_week` reads, works it out and writes.
- `db/queries/planner.sql`: `ListReplanCandidates`; `MoveGeneratedTask` (sets a day on a row with no outcome and not placed by hand, like `MoveItemTask`); `UndoGeneratedMove` (puts a row back only if it's still on `to`). Then `sqlc generate`.
- `app/turnover/routes.py` (or a new `app/planner_routes.py` if that reads better): the two routes, the user lock, audit.
- `app/tasks/models.py`: `Move`, `Replanned`, the request bodies.
- No migration. `task_weeks.placed_by_hand` already exists (#72) and is all this needs.
- Docs in the same work (parent repo PR): ADR-013 amended, the first time the planner moves rows already on a day, on request; `flows.md` "The week"; `product-rules.md` rule 2 if it says placement happens only at opening; `planner.md` and this map; the brief's status line.

## Commands

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
sqlc generate
uv run python -m app.openapi
```

## Testing

`replan` is pure, so it gets unit tests in `tests/test_planner.py`. Routes are tested through the client, with the clock pinned.

- Wednesday, a goal with 3 sessions on Mon (undone), Wed and Fri, and a hand-placed task crowding Friday. From tomorrow, Friday's session moves to the lightest free day; Monday's and Wednesday's stay. With `includeToday`, Wednesday's can move too.
- A session moved by hand, a fixed-day item, a done session, a task added by hand, a carried-over flexible task and a set-aside session all keep their places.
- A session in the bank (sent there, or one that didn't fit) is placed when a day is free, and it is listed in `moves` with `from: null`.
- One that can't find a day keeps its day; nothing goes to the bank.
- Re-plan twice in a row: the second answer has no moves. The same goes for a week where nothing needs to move.
- Next week, open since Tuesday: its whole week re-plans, and this week is unchanged. Next week before it opens, the week after it and a past week are each a 409.
- After a Thursday wrap-up, re-planning the new week spreads its sessions and flexible tasks together over the leftover days and the week, from tomorrow or from today with `includeToday` (#95); the week's counts read the same, and undo puts back what moved. New recurring work arriving still lands from Monday.
- Undo puts every row back. A row moved by hand, or ticked, since the re-plan stays. A second undo changes nothing.
- `replanWeek` and `undoReplan` go in `test_repeats.py` and `test_user_lock.py`; audit rows for both.

## Success criteria

- [ ] Re-plan places only the app's own open recurring work, from the right first day, using the planner's existing rule.
- [ ] Nothing placed by hand, fixed-day, done, missed or added by hand moves. Nothing lapsed comes back. Nothing goes to the bank.
- [ ] The answer lists exactly the rows that moved, and one undo puts them back unless the person has since changed them.
- [ ] Ruff, mypy and pytest pass; `openapi.json` is regenerated; ADR-013, `flows.md` and `planner.md` are updated.

## Boundaries

- **Always:** keep `place` the only placement rule, apart from the spread over the days a wrap-up left (`place_with_leftover`, #95); write only rows that aren't placed by hand and have no outcome; leave the days before the first day alone.
- **Ask first:** any new column or table; placing anything that isn't recurring work; a change to `place` itself.
- **Never:** re-plan without a request; move a hand placement; write to today unless `includeToday` asks.

## Decisions

1. **The bank.** **Settled (Jan, 2026-12-09):** recurring work in the bank is placed too. The bank holds what the person means to do that week. Tasks added by hand, steps and carry-overs stay for the person to place (ADR-013) until smarter scheduling is taken up. The cost: a session the person sent to the bank on purpose goes back on a day. Undo, or banking it again, covers that.
2. **Where undo lives.** Recommended: the phone sends back the moves it was given. This needs no table or column, and each row is guarded by "still on `to`, not placed by hand". The other way, the server keeping the last re-plan, needs a table for a toast that lasts seconds.
3. **What counts as moved.** Recommended: a row whose day changed, including bank to day. A row re-placed on its own day isn't counted.
4. **A candidate that finds no day.** Recommended: it keeps its day (5 above), so re-plan never empties a day into the bank. This is rare: it takes a session moved by hand onto a day that the group would otherwise need.
5. **Undo onto a day that has passed** (re-plan just before midnight, undo after). Recommended: that row stays where re-plan put it, since nothing is placed before today.

## As built

- **`Move` is `{ taskId, fromDay, toDay }`,** not `from` and `to`. `from` is a Python keyword, and `fromDay` says what it holds. The body's `includeToday` defaults to false.
- **Fewest moves.** Within a group, a task already on one of the days the rule picks stays there, and only the rest move. Without this, spreading three sessions from Fri–Sun to Thu–Sat would have shifted all three and reported "3 tasks moved", when really one moved from Sunday to Thursday. The days chosen are still `place`'s.
- **Decision 4, made safe.** A group in which a task on a day finds no day keeps *all* its days (not just that task's), and counts on them for the groups after. Moving the rest could otherwise put two of a goal's sessions on one day. A group's tasks on days are placed ahead of its bank tasks, so when days run short, a bank task is the one left out.
- **The code** is `replan`, `fits` and `fewest_moves` in `app/planner.py` (pure; its result is a `Shift`, apart from the API's `Move`), and `replan_week`, `first_day` and `undo_replan` in a new `app/turnover/replan.py`. The routes sit beside `planNextWeek` in `app/turnover/routes.py`. The queries are `ListReplanCandidates`, `MoveGeneratedTask` and `UndoGeneratedMoves` in `db/queries/planner.sql`. Undo is one statement over all the moves: arrays of task, from and to days, and a `to_bank` flag for each, since the generated params take no null in a date array.
- **Repeats.** Sent twice, `replanWeek` changes no data, but its second answer has no moves, so it's in `SAYS_WHAT_IT_DID` in `tests/test_repeats.py` rather than `CASES`, with its own test in `tests/test_replan.py`. `test_other_user.py` runs it too. `undoReplan` is an ordinary case.
- **The leftover days (#95, 2026-12-09).** After a mid-week wrap-up, re-planning the current week may use the days the wrap-up left, so an early wrap-up never leaves days with nothing planned (Jan, chosen over reopening a wrapped-up week). `first_day` starts at `leftover_from` rather than Monday. `place_with_leftover` then spreads every candidate together, evenly, over all the days from the first to Sunday (`spread` over the lot), the goals and items taking the chosen days in turn in the planner's order; one a day from each, nothing before a group's start, and a task whose turn finds no such day takes the lightest day that suits it. Jan chose this on 2026-12-09 after two tries: spreading each goal on its own left the leftover days empty, and giving each leftover day one task first (check LATER-26, a Wednesday wrap-up) left the week after them empty. `place` itself still keeps to Monday to Sunday; `fits` uses `place_with_leftover` too, so the two agree on what fits. A fixed-day item is never a candidate, and `place_with_leftover` refuses one. After a wrap-up on Sunday night, that Sunday is the only leftover day: re-plan with `includeToday` may put a task on it, as on any leftover day. New recurring work never lands on a leftover day.
