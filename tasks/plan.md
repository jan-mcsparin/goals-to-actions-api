# Plan: re-plan a week on request, with undo (#77 + front end #123, review part E)

Specs: [`specs/replan.md`](../specs/replan.md) and [`../web-frontend/specs/123-replan.md`](../../web-frontend/specs/123-replan.md), both approved 2026-12-09. One plan for both repos, as #75's.

## Overview

Two new API writes, `replanWeek` and `undoReplan`, run the planner's existing `place` again over the app's own open recurring work: on days from the first day on, and in the bank. They return the moves, and undo sends them back. There's no migration: `task_weeks.placed_by_hand` is all it needs. The front end adds a quiet link and sheet on Week and a toast with undo. Its changes are additions only, so the API can merge first; the front end follows once `openapi.json` has the new routes.

## Dependency graph

```
planner.sql: ListReplanCandidates, MoveGeneratedTask, UndoGeneratedMove ── sqlc generate
  └── planner.replan (pure, reuses place / groups_of)
        └── replan_week, undo_replan (rules) ── routes + models ── openapi.json
              └── front end: types, realPlan + mock ── domain/replan.ts ── useWeek ── ReplanSheet + Week
                                                                                         └── docs, checks
```

## Decisions made here

- **`replan` is pure.** It takes the week, the first day, the load without the candidates, the groups (`groups_of` over the candidates, with the other rows of the week as `others`) and each candidate's current day. It returns `Move`s only where the day differs. A candidate `place` leaves out keeps its day (spec 5). `replan_week` reads, calls it and writes with `MoveGeneratedTask`. It doesn't go through `place_new_work`, because `PlaceGeneratedTask` only writes rows in the bank.
- **The first day:** the current week from `max(today or tomorrow, Monday)`. Next week from its Monday. Anything else is a `NotAllowed` (409). This uses `open_weeks`, as `plan_next_week` does.
- **The routes live in `app/turnover/routes.py`** beside `planNextWeek` and `wrapUpWeek`: the same week path, `Today` and lock. Audit actions `re-plan week` and `undo re-plan`. Both take `lock_user`.
- **Undo checks each move** in SQL (`UndoGeneratedMove`): the row must still be on `to`, have no outcome and not be placed by hand. In rules, it also checks that `from` is null or a day from today on within the week. A move that fails either check is skipped, never an error.
- **Front end:** the real calls go in `api/realPlan.ts` beside `planNextWeek`. The mock's re-plan spreads candidates one per owner per day over the days left, enough for the click-through. `useWeek` holds the moves with the toast, as `useGoal` holds `undoPause`.

## Tasks

### API (`api/`, branch `replan`)

1. **Queries and generated code.**
   - `ListReplanCandidates(user_id, week, first_day)`: rows with no outcome, not placed by hand, whose task is generated, not fixed-day and has `carried_over = 0`, and that are in the bank or on a day from `first_day` on.
   - `MoveGeneratedTask`.
   - `UndoGeneratedMove(task_id, week, from, to)`.
   - `sqlc generate`.
   - Test through the connection fixture that each query skips what it should (a hand placement, a done row, a fixed-day row, a carried-over row, a row before the first day).
2. **`planner.replan` (pure).** Tests in `tests/test_planner_rule.py`:
   - a crowded Friday session moves to the lightest free day;
   - Monday's undone session and today's (from tomorrow) count as taken (`beside`);
   - a whole week with nothing earlier is spread as at opening;
   - a bank session is placed (`from: None`);
   - one with no free day keeps its day;
   - a second run over the result gives no moves.
3. **`replan_week` and `replanWeek`.** `ReplanRequest`, `Move`, `Replanned` in `app/tasks/models.py`. The rule in `app/turnover/rules.py`; the route; `openapi.json`. Client tests in `tests/test_replan.py`, clock pinned to Wednesday 18 Nov:
   - from tomorrow and with today;
   - what stays: a hand move, fixed-day, done, added by hand, carried over, set aside;
   - next week open since Tuesday, with this week unchanged;
   - 409 for next week before it opens, the week after and a past week;
   - after a Thursday wrap-up, nothing goes on the leftover days;
   - Sunday without today: no moves;
   - another user's week; the audit action.

   Plus a line each in `test_repeats.py` and `test_user_lock.py`.
4. **`undo_replan` and `undoReplan`.** `UndoReplanRequest`; the rule; the route; `openapi.json`. Tests:
   - everything goes back;
   - a row moved by hand since stays, and so does one ticked since;
   - a `from` before today is skipped;
   - a second send changes nothing;
   - a move naming another user's task changes nothing;
   - the audit action.

   Plus `test_repeats.py` and `test_user_lock.py`.

Checkpoint 1: ruff check, ruff format --check, mypy and pytest, run by a Sonnet agent. Then review the contract before the front end starts.

### Front end (`web-frontend/`, branch `replan`)

5. **Types and client.** `npm run api:types`; `Move` and `Replanned` in `api/types.ts`; `replanWeek` and `undoReplan` in `api/realPlan.ts` and the mock (`client.ts`, `mockData.ts`). Tests: `realPlan.test.ts` (path, body, answer), `client.test.ts` (the mock moves, its undo puts them back, a second re-plan finds nothing).
6. **`domain/replan.ts`.** `replannable(week, today)`, `canChooseToday(week, today)` (false on Sunday), and `replannedLine(count)`. Tests: each kind of task in and out, including Sunday, and the lines for 0, 1 and 2.
7. **`useWeek`.** `replanLink` ("rest of this week" or "next week", or nothing: hidden by `replannable`, and on the start line); `replan(includeToday)`, which keeps the answer (`stored.keep`) and shows the toast; `undo`, held with the toast; the offline, failure, failed-undo and 409 paths, as `planNext` handles them. Tests in `useWeek` and `Week.test.tsx` with the mock.
8. **`ReplanSheet` and Week.** The sheet as `e1` and `e2`: the From tomorrow / Include today choice only when `canChooseToday`; Cancel sends nothing; every control is labelled (the #122 guard). Week puts the link under the days, above Wrap up, and wires the toast's tap to `undo`. Tests: the sheet, and the link on Week (shown and hidden; never on Today).

### Docs (parent repo, branch `replan-docs`)

9. **Docs.**
   - ADR-013: the amendment (re-plan on request moves rows already on a day; a "Revisited 2026-12-09" section).
   - `flows.md` "The week"; `product-rules.md` rule 2 if it needs it; `docs/screens/README.md` (Week, Next week).
   - `docs/checks/07-later-weeks.md`: LATER checks for this week from tomorrow, with today, next week, nothing to move, undo, and the hidden link.
   - The brief's Built line. The API map row and front-end index say Built.

Checkpoint 2: both repos' checks (pytest and the rest; `npm test`, lint, tsc, build), run by a Sonnet agent. Then a live run of the new checks on the real API, as a verification user at iPhone width: crowd a day, re-plan, see the moves, undo, re-plan next week.

Then review, and the PRs: "Closes #77" (API), "Closes #123" (front end), and docs referencing both. The API merges first.

## Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| `groups_of`' `earlier_days` counts a candidate's own lifted row as taken | High: nothing would move | `replan` builds `others` without the candidates; task 2 tests a crowded day moving |
| The phone's `replannable` and the API's candidates drift, so the link shows with nothing to move | Low: the toast then says "Nothing needed to move." | One mirrored rule with tests on both sides naming the same cases |
| A queued move hasn't reached the API when re-plan runs | Med | `request.ts` waits for the queue (`afterQueue`), as `planNextWeek` does |
| Undo after a check-off or a hand move clobbers it | Med | The SQL guard (still on `to`, no outcome, not by hand), with task 4 tests |

## Open questions

None. The specs' decisions are settled.
