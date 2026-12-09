# Plan: the fixed-day note names the item's real day (API #93 + front end #140)

Specs: [`specs/fixed-schedule.md`](../specs/fixed-schedule.md) and [`../web-frontend/specs/140-fixed-day-note.md`](../../web-frontend/specs/140-fixed-day-note.md), both approved 2026-12-09 with every decision as recommended. One plan for both repos, as for #75 and #77.

## Overview

The API adds `Task.fixedSchedule`, the item's weekly or monthly schedule, set exactly when `fixedDay` is true. The front end's `fixedDayNote` reads it instead of guessing from `plannedDay`. A monthly item's task then says "it stays on the 1st" or "on the last day", and a weekly one names its weekdays wherever the task sits. The docs follow.

## Architecture decisions

- **The field reuses the schedule models** (`WeeklySchedule | MonthlySchedule`), so the front end reads it with `repeatText`'s helpers (API decision 1).
- **No migration and no new route.** Four row queries add `item_weekdays` and `item_day_of_month`, `ListSteps` adds typed nulls, and `Task.from_row` builds the schedule next to `is_fixed_day`.
- **Optional with an empty default,** so a week kept on the phone, or a queued response, still reads. The front end falls back to "its usual day".
- **The note names the days after a move too**, and an every-day item reads "it stays every day" (front-end decisions 1 and 2).

## Task list

### Phase 1: API (branch `fixed-schedule`, PR closes #93)

#### Task 1: The task carries its item's schedule

**Description:**
- In `db/queries/tasks.sql`, add `item_weekdays` and `item_day_of_month` to `GetTaskView`, `ListWeekTasks`, `ListUpcoming` and `ListDatedTasks`, and typed nulls to `ListSteps`. Then run `sqlc generate`.
- In `app/tasks/models.py`, add `fixed_schedule: WeeklySchedule | MonthlySchedule | None = None` with a description. Add `fixed_schedule_of(row)` beside `is_fixed_day`, built only for a fixed-day task, using `WEEKDAYS` from `recurring_items/models.py`.
- Regenerate `openapi.json`.

**Acceptance criteria:**
- [ ] A weekly item on Monday and Thursday: both its tasks read `{"kind": "weekly", "weekdays": ["monday", "thursday"]}` on the week read
- [ ] A monthly item on the 31st reads `dayOfMonth: 31`, and one on the 1st reads `dayOfMonth: 1`
- [ ] A Monday item added on the pinned Wednesday: its task is on today and still carries Monday
- [ ] Empty for a flexible item's task, a goal session, a task added by hand, a carried-over fixed-day task, a step and an upcoming task
- [ ] `updateTask`'s answer carries it too
- [ ] `openapi.json` lists `fixedSchedule` as optional on `Task`

**Verification:**
- [ ] `uv run pytest tests/test_week_read.py tests/test_item_tasks.py tests/test_contract.py`
- [ ] All four checks: ruff, ruff format, mypy, pytest

**Dependencies:** None

**Files likely touched:** `db/queries/tasks.sql`, `app/db/tasks.py` (generated), `app/tasks/models.py`, `tests/test_item_tasks.py` (or a new `tests/test_fixed_schedule.py`), `openapi.json`, `specs/fixed-schedule.md` (As built, if anything changes)

**Estimated scope:** M

### Checkpoint: API
- [ ] The four checks pass, and the PR is open

### Phase 2: Front end (branch `fixed-day-note`, PR closes #140)

#### Task 2: Types and the mock

**Description:**
- Run `npm run api:types`.
- In `api/client.ts`, `taskOut` sets `fixedSchedule` from the item's schedule when the task is fixed-day, and null otherwise.
- Any `Task` literal tsc flags (mock data, test fixtures) gets `fixedSchedule`.

**Acceptance criteria:**
- [ ] `openapi.ts` has `fixedSchedule` on `Task`, generated
- [ ] The mock's fixed-day tasks carry their item's schedule; others carry null
- [ ] tsc is clean

**Verification:** `npx tsc -b`; `npm test -- src/api`

**Dependencies:** Task 1

**Files likely touched:** `src/api/openapi.ts`, `src/api/client.ts`, `src/api/client.test.ts`, `src/api/mockData.ts`

**Estimated scope:** S

#### Task 3: The note names the item's days

**Description:** `fixedDayNote(task)` in `domain/taskSheet.ts` reads `task.fixedSchedule`:
- weekly: "Thursdays", "Mondays and Thursdays", "Mondays, Wednesdays and Fridays", and all seven as "it stays every day";
- monthly: "the 1st", or "the last day" for the 31st;
- missing: "its usual day".

The `plannedDay` guess and the moved-by-hand branch go. The plural list and the ordinal come from `domain/recurring.ts`: export what's needed next to `repeatText`, with no second copy.

**Acceptance criteria:**
- [ ] `taskSheet.test.ts` covers one, two, three and seven weekdays, the 1st, the 31st and a missing field, and the same days after a move by hand
- [ ] The sheet test in `Day.test.tsx` opens a monthly item's task and finds "Moves this week only; it stays on the 1st."
- [ ] Today and Week still show the right note for a weekly item

**Verification:** `npm test`, `npm run lint`, `npx tsc -b`, `npm run build` (after `nvm use`)

**Dependencies:** Task 2

**Files likely touched:** `src/domain/taskSheet.ts`, `src/domain/taskSheet.test.ts`, `src/domain/recurring.ts`, `src/domain/recurring.test.ts`, `src/screens/Day.test.tsx`

**Estimated scope:** M

### Checkpoint: Front end
- [ ] The full checks pass, and spec 140 gets an As built section if anything changed

### Phase 3: Docs and the live check (parent repo, branch `fixed-day-note-docs`, "Part of" both issues)

#### Task 4: Docs and checks

**Description:**
- `docs/screens/README.md`, the task sheet: the note's examples, with a monthly one ("it stays on the 1st").
- `docs/checks/04-recurring.md`:
  - REC-14 expects the item's weekday.
  - A new check, REC-15, opens the task of a monthly item on the last day and expects "it stays on the last day".
- Both specs' status lines move to built, with both spec indexes.

**Acceptance criteria:**
- [ ] The screens README and REC-14 match the new note, and REC-15 is added
- [ ] A Sonnet agent runs REC-14 and REC-15 in the browser on the real API with a fresh user, and both pass

**Verification:** the agent's report

**Dependencies:** Tasks 1 and 3, both running locally

**Files likely touched:** `docs/screens/README.md`, `docs/checks/04-recurring.md`, both specs, both spec READMEs

**Estimated scope:** S

### Checkpoint: Complete
- [ ] All acceptance criteria are met, and three PRs are open, with the API's merged first

## Risks and mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| `ListSteps` drifts from the other row types and breaks the `TaskRow` union | Med | Typed nulls in `ListSteps`; mypy catches a missing attribute |
| A week kept from before has no `fixedSchedule` | Low | The field is optional, and the note falls back to "its usual day" |
| The mock's `fixedDay` ignores carry-over, unlike the API | Low | Leave it, and set `fixedSchedule` from the same `isFixedDayTask` so the two agree within the mock |

## Open questions

None.
