# Plan: count recurring items under an aspiration as goal work (#74, review M8)

## Overview

Product rules (and flows, decided Nov 16) say a recurring item under an aspiration is planned as
goal work; with none it's upkeep. The counts by origin (rule 11) still put every recurring
item's task under upkeep. This makes the week, day and expected counts follow the rule, and the
front end's own recount (the queue's replay) and mock agree with the server.

## What's already there

- The week read's rows carry the item's aspiration (`aspirationId`, from
  `coalesce(goals.aspiration_id, items.aspiration_id)`), and the expected counts read each
  `RecurringItem`, which has `aspiration_id`. No query or migration needed.
- Criterion 2 (counts for an unopened week marked as expected) is already met: `Week.opened`
  says whether the week has opened, `WeekCounts` documents actual vs expected, and the front end
  shows "Expected, from your goals and recurring items" (#118). This plan only checks it and
  says so on the issue.
- A deleted aspiration sets its items' `aspiration_id` to null, and retiring one pauses its
  items, so neither needs a rule here.

## Decisions

- **No contract change.** `goalSessions` keeps its name and now means goal work: a goal's
  weekly-target tasks plus tasks of recurring items under an aspiration. Field descriptions in
  `WeekCounts` say so. `upkeep` is recurring items under none.
- **`goals` stays a count of goals** (those with weekly-target tasks). An aspiration isn't a
  goal, so its items don't add to it.
- **Front-end wording (open question below):** with goal work but no goals, the line would read
  "3 for 0 goals". Recommended: show "3 for goals" when `goals` is 0, as "0 for goals" already
  does.

## Tasks

### API (`api/`, branch `goal-work-counts`)

1. **Actual and day counts** (`app/tasks/fullness.py`: `actual`, `by_day`, one `bucket(row)`
   helper both use). Failing tests first in `tests/test_week_read.py` (or a new
   `tests/test_goal_work_counts.py`): a week with an item under an aspiration and one under
   none counts one in `goalSessions` and one in `upkeep`, by day too; `goals` unchanged.
2. **Expected counts** (`expected_counts`): items under an aspiration add to `goal_sessions`.
   Test in `tests/test_any_week.py` or `tests/test_coming_up.py`: the expected counts for a
   later week split the same way; after opening, expected and actual agree.
3. **Contract and docs:** `WeekCounts`/`DayCounts` field descriptions, `openapi.json`
   regenerated; module docstring.

Checkpoint: ruff check, ruff format --check, mypy and pytest by a Sonnet agent.

### Front end (`web-frontend/`, branch `goal-work-counts`)

4. **Replay and mock agree with the server:** `domain/replay.ts`'s bucket and
   `api/mockWeek.ts`'s `countsOf` put a `recurringItem` task with an `aspiration` under
   `goalSessions`. Failing tests first (replay: moving such a task changes the day's
   goal-sessions count; mock: counts split). `npm run api:types` for the new descriptions.
5. **Counts line** (if the open question goes that way): `countsLine` reads "N for goals" when
   `goals` is 0. Test in `domain/week.test.ts`.

### Docs (parent repo, branch `goal-work-counts-docs`)

6. `docs/product-rules.md` rule 11: "goal work (goal sessions, and recurring items under an
   aspiration), upkeep (recurring items under none) and tasks added by hand". Same words in
   `docs/screens/README.md` (Fullness) and `docs/flows.md` (Any week) where they name origins;
   the brief's Built line gets "#74".

Checkpoint: tests, lint, tsc, build in both repos by a Sonnet agent; a live check on the real API
(verification user): an item under an aspiration shows in the goal count on Week, this week and
an unopened one.

Then review, PRs ("Closes #74" in the API PR; front end and docs PRs reference it).

## Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| Front end recounts a queued move by origin alone, so counts jump when the fresh read lands | Med | Task 4 changes the replay's bucket in the same release |
| A stored week from before the change shows old counts until it's read again | Low | It's replaced by the next read; nothing to migrate |

## Open question

- With goal work from aspiration items only, the counts line: "3 for goals" (recommended), or
  count each such aspiration as a "goal" in `goals`?
