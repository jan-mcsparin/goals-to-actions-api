# Implementation Plan: Milestones in date order, undated ones placed by hand (#73)

Spec: [`specs/milestone-order.md`](../specs/milestone-order.md). Tasks: [`todo.md`](todo.md). (Plans for earlier specs are in git history.)

## Overview

`position` becomes the timeline order: hit and not-yet milestones first, then the upcoming ones, with a dated one placed by its date when it's added or its date changes and an undated one where the person puts it. `updateMilestone` becomes a plain edit; the not-yet follow-up (Move, Adjust) moves to a new `adjustMilestone`. A data migration puts existing goals into that order once.

One PR in the API, branch `milestone-order`, "Part of #73" until the docs land, then "Closes #73". One data-only migration. A parent-repo PR for `flows.md` flow 6 and `data-model.md`. The front end's #115 follows, with the regenerated `openapi.json`.

## Architecture decisions

- **The order is worked out in Python, written with the existing `SetMilestonePositions`.** It renumbers from an id list in one statement, and the position constraint is deferrable, so milestones can trade places. No new query.
- **Two pure functions in `app/milestones/order.py`** (no database), so the rules are tested on their own:
  - `placed_by_date(rows, placed_id) -> list[UUID]`: the goal's ids with `placed` taken out and put just before the first upcoming dated milestone with a later date, or last. Never before a hit or not-yet one.
  - `reorder_allowed(rows, ids) -> bool`: hit and not-yet keep their positions, dated upcoming ones keep their order, undated upcoming ones stay after the last hit or not-yet one.
  `rules.py` stays the writes; `order.py` is new because the two functions are the part worth testing apart, and `rules.py` is already long.
- **`add`**: inserted last by `AddMilestone` (unchanged), then, when dated, re-placed with `placed_by_date`. A repeat finds the row and returns before either step, as now.
- **`update`** (plain): line and date set, status untouched, nothing pushed (`UpdateMilestone` loses its status `case`, or a new query `EditMilestone` does it; the first, since `adjust` sets status itself). Re-placed only when the row is upcoming, the new date isn't empty and differs from the old.
- **`adjust`**: today's `update` body (push, then line and date) plus `status = 'upcoming'`; 409 on a hit milestone. `MilestoneEdit` is its body. No re-placing.
- **The migration** numbers each goal's milestones in SQL with window functions: hit and not-yet first by position; then the upcoming ones' slots, where the dated slots are refilled by the dated ones in `(target_date, position)` order. It runs `set constraints milestones_position_unique deferred` first. Down does nothing.
- **No schema change,** so `schema.sql` and `app/db/` change only if `UpdateMilestone` does.

## Tasks

1. **The order functions.** `app/milestones/order.py` with `placed_by_date` and `reorder_allowed`; `tests/test_milestone_order.py` on rows built in memory: an empty upcoming part, ties, Jan 1 / *undated* / Mar 1 + Feb 1, a not-yet Next with an earlier-dated upcoming one, each refusal the spec lists, the current order allowed. (S)
2. **Add sorts a dated milestone in.** `rules.add` re-places after the insert. Tests in `test_milestones.py`: added out of date order, read back in date order; undated last; the Feb 1 case; never before a not-yet one; the same add twice unchanged. (S)
3. **A plain `updateMilestone` and a new `adjustMilestone`.** `rules.update` as above; `rules.adjust` and `POST /milestones/{id}/adjust` (`adjust_milestone`, `NOT_FOUND | NOT_ALLOWED`, audit action "adjust milestone"). The existing push and not-yet tests move to `adjust`; new ones for `update`: re-sorts an upcoming one and no other, a line-only edit and a cleared date move nothing, a not-yet one stays not yet and Next, a hit one stays put, nothing pushed. `adjust`: 409 on hit, 404 for another user's, twice is one change. A case in `test_repeats.py`, a line in `test_user_lock.py`. (M)
4. **Reorder's rule.** `rules.reorder` checks `reorder_allowed` (409 "Only a milestone with no date can be moved."). Tests: an undated one moved first among the upcoming ones becomes Next and can be checked in; moving a dated one, passing a hit or not-yet one, refused; the current order accepted. The existing reorder test is rewritten with undated milestones. (S)
5. **The migration.** `db/migrations/<timestamp>_milestones_in_date_order.sql`; `bin/dbmate up`, `bin/dbmate --test up`. Test (in the style of `test_milestones_table.py`): rows put out of order by hand, the migration's `update` run again, read back in order with undated ones in their slots and hit ones first. If running the up block from a test is awkward, the numbering goes in a named query the migration repeats, and the test calls the query. (S)
6. **Contract and docs.** `uv run python -m app.openapi`; route and model descriptions. `specs/milestone-order.md` status (built, with anything changed under "As built"), notes under `milestones-check-ins` settled 2 and 4, `specs/README.md` row 21 (built). Parent repo (own branch and PR): `flows.md` flow 6 (the order; a plain edit pushes nothing, Move and Adjust do), `data-model.md` (milestones: what `position` means), the brief's status line. (S)

## Checkpoints

- After each task: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, the touched tests.
- After task 3: the whole milestone suite (`test_milestones.py`, `test_delete_milestone.py`, `test_repeats.py`, `test_user_lock.py`), since the old `update` behaviour moves.
- After task 6: the full suite by a Sonnet agent; then review and the PRs. Then the front end's #115 is planned against the new `openapi.json`.

## Risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| The front end's not-yet card sends Move and Adjust as `updateMilestone` until #115 ships, so the card stays until Keep | Low (settled: accepted) | #115 next; say so in the PR |
| The migration renumbers with the unique constraint checked per row | Med | `set constraints ... deferred` in the migration; tested |
| Legacy hand order put an upcoming milestone before a hit one | Low | The migration's first rule puts hit and not-yet ones first |
| Other reads rely on `position` meaning "added order" (week read's milestone dates, "Milestone 2 of 6") | Low | They read it as timeline order, which is what they show; checked in task 3's suite run |

## Open questions

None. One small call made here, for your OK: the order functions go in a new `app/milestones/order.py` rather than in `rules.py`.
