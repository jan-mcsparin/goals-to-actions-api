# Implementation Plan: Put a waiting step on a day (#60)

Spec: [`../specs/place-waiting.md`](../specs/place-waiting.md). Tasks: [`todo.md`](todo.md). (Plans for earlier specs are in git history.)

## Overview

`placeTask` gains one case: an open task added by hand with no row in play gets a hand-placed row on the day sent, in that day's week. One PR in the API, branch `place-waiting`, closing #60, merged before web-frontend #31's PR. No schema change, no new query.

## Architecture decisions

- **The no-row case comes after `already_there` and before `row_in_week`,** so a repeat still returns early and every task with a row keeps today's path untouched.
- **`place_waiting` reuses what exists:** `get` for the task's state and origin, `day_allowed` for the day, `add_row` for the row, and the goal's status for set aside, as `add` reads it. A row already in the day's week (set aside) is a 409, as `move_to_week` refuses it.
- **`Placing.week` stays required** and isn't checked for a waiting task; its description says so.

## Tasks

1. **The rule and its tests.** `place_waiting` in `rules.py`; `Placing` description in `models.py`; cases in `test_task_moves.py` (each placed day, set aside under a paused goal and back on resume, every refusal, the audit action) and `test_repeats.py`; `openapi.json` regenerated. (S)
2. **Docs and the check.** Spec status and As built; the map's module 17; `../docs/data-model.md` ("A one-off goal's waiting steps": put on a day from the goal's page) on a parent-repo branch. The four checks. (S)

## Checkpoints

- After 1: the four checks pass; `openapi.json` changes only in `Placing`'s description.

## Risks

- **A waiting task due in a later, unopened week** is placed by the same rule; opening that week must keep the pinned row and not add a second (`on-a-day` decision 5 already covers pinned rows). One test places a due task and opens its week.
