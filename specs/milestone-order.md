# Spec: Milestones in date order, undated ones placed by hand

Status: built 2026-12-07 (plan in `../tasks/plan.md`; what changed while building is under As built); decisions 1 to 6 and both open questions settled by Jan as recommended, 2026-12-07. Issue: [#73](https://github.com/jan-mcsparin/goals-to-actions-api/issues/73). From the [design review round 1 brief](../../docs/briefs/design-review-round-1.md), part B. An addition to `milestones-check-ins`. The front end's [#115](https://github.com/jan-mcsparin/goals-to-actions-web-frontend/issues/115) ([`specs/115-milestone-sheet.md`](../../web-frontend/specs/115-milestone-sheet.md), "Needs from API #73") waits on it.

## Objective

Milestones run in the order they were added, so an undated one added late always sits last and can never become Next. After this, a dated milestone sorts into place by its date when it's added or its date changes, and an undated one sits where the person puts it. Next stays the first milestone not hit, and a not-yet one stays Next until it's hit (flow 6).

Two more changes come with it, because the milestone sheet (#115) edits any milestone:

- **A plain edit is plain.** `updateMilestone` changes the line and date and nothing else: no status change, no pushing later dates.
- **The not-yet follow-up gets its own call.** Move the date and Adjust the milestone become `adjustMilestone`, which does what `updateMilestone` does today: back to upcoming, and later dated milestones pushed out.

References: [`milestones-check-ins`](milestones-check-ins.md) (settled 2, 4, 5), [`data-model.md`](../../docs/data-model.md#milestones), [`flows.md`](../../docs/flows.md) flow 6.

## How the order works

`position` stays the one stored order and becomes the timeline order: `listMilestones` and the goal's page keep reading `order by position`. What changes is who sets it.

**The timeline has two parts.** First the milestones already checked in, hit ones and at most one not-yet one (Next), in the order they happened. Then the upcoming ones. Nothing ever moves into or within the first part except by checking in, so a check-in never passes over a milestone and history stays put.

| Event | What moves |
| --- | --- |
| Add, dated | It goes in among the upcoming ones: just before the first upcoming dated milestone with a later date, or last if there's none. Equal dates keep the order they were set. |
| Add, undated | Last. |
| Plain edit of an upcoming milestone that changes its date (or gives it one) | Taken out and put back as a dated add would be. Nothing else moves. |
| Plain edit that clears the date, or leaves it as it was | Nothing. An undated one stays where it is. |
| Plain edit of a hit or not-yet milestone | Nothing: its line and date change in place. |
| `adjustMilestone` (Move, Adjust) | Nothing: the milestone stays Next. Later dated ones are pushed out by as many days, never past the deadline, so they keep their order. |
| `keepMilestone`, check-in, delete, goal edits | Nothing (delete closes the gap, as now). |
| `reorderMilestones` | Only undated upcoming milestones move, among the upcoming ones. |

"Just before the first later one" rather than "just after the last earlier one" keeps an undated milestone next to the one it was placed after: with Jan 1, *undated*, Mar 1, a milestone dated Feb 1 goes between *undated* and Mar 1.

**Reorder's rule.** `ids` must name every milestone of the goal once (as now), and:

- the hit and not-yet milestones keep their positions;
- the dated upcoming ones keep their order among themselves;
- an undated upcoming one may move anywhere among the upcoming ones.

Anything else is a 409 ("Only a milestone with no date can be moved."). Sending the current order is accepted and changes nothing.

The order is worked out in `app/milestones/rules.py` (a small pure function: the current rows and the event in, the new id order out) and written with the existing `SetMilestonePositions`, so no new query is needed for it.

## The contract

| Operation | Route | Body | Change |
| --- | --- | --- | --- |
| `addMilestone` | `PUT /api/milestones/{id}` | as now | A dated one sorts in. |
| `updateMilestone` | `PATCH /api/milestones/{id}` | as now (`measurableLine`, `targetDate`, sent whole) | Status unchanged, nothing pushed; an upcoming one re-sorts when its date changes. |
| `adjustMilestone` (new) | `POST /api/milestones/{id}/adjust` | `measurableLine`, `targetDate`, sent whole | Today's `updateMilestone`: a not-yet one becomes upcoming; a date moved later pushes the later dated ones out. A 409 on a hit milestone. On an upcoming one it's the same edit, so sent again it changes nothing. |
| `reorderMilestones` | `POST /api/goals/{id}/milestones/reorder` | as now | The rule above. |
| `keepMilestone`, `checkIn`, `deleteMilestone`, `getGoal` | | | Unchanged. |

Each still returns the goal's page and needs `X-Time-Zone`. No write here is queued. `openapi.json` is regenerated; the front end regenerates its types in #115.

## Existing data

A migration (data only, no schema change) puts every goal's milestones into the shape above, once: hit and not-yet ones first in their current order, then the upcoming ones, with the dated ones filling the dated ones' slots in date order and the undated ones staying in theirs. The down migration does nothing (the old hand order isn't kept). Existing data is Jan's and a few testers', so this is mostly a guarantee rather than a visible change.

## Decisions

Settled by Jan, 2026-12-07, as recommended.

1. **One stored order, not a sort at read time.** `position` is the timeline; dates set it only when a date is set. Sorting at read time would move an undated milestone whenever a dated one around it changed, which is what the brief rules out, and it would make Next shift without anything the person did.
2. **Only upcoming milestones sort** (front-end decision 2 and recommended 5). A hit milestone with a corrected date stays in place; a not-yet one stays Next until it's hit.
3. **Only the edited milestone moves.** Keep doesn't re-sort. So in a rare case dates can sit out of order: an upcoming milestone dated before a not-yet one stays after it, and still does once that one is kept. Next never jumps without the person moving something.
4. **A dated one goes just before the first later dated one** (table above), so undated milestones stay after the one they were placed after (front-end recommendation).
5. **The follow-up is a new action, `adjustMilestone`,** rather than a flag on `updateMilestone` (front-end suggestion). `keepMilestone` stays.
6. **A plain edit never pushes later dates.** The brief: "Editing a milestone doesn't shift later ones. Only Not yet → Adjust the milestone shifts them." This replaces `milestones-check-ins` settled 2 for plain edits.

## Commands

As shared:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
bin/dbmate up && bin/dbmate --test up   # the data migration
sqlc generate                           # only if a query changes
uv run python -m app.openapi            # regenerate openapi.json
```

## Project structure

- `app/milestones/rules.py`: the order function, `add` and `update` placing by it, `adjust` (today's `update`), the reorder rule.
- `app/milestones/routes.py`, `models.py`: `adjust_milestone`; the body reuses `MilestoneEdit`.
- `db/migrations/<timestamp>_milestones_in_date_order.sql`: the one-off renumbering.
- `db/queries/milestones.sql`: unchanged unless the migration's logic is better as a query.
- `tests/test_milestones.py`; a case for `adjustMilestone` in `tests/test_repeats.py` and a line in `tests/test_user_lock.py` (it takes the user lock).
- `openapi.json`.
- Docs, in the same work: `docs/flows.md` flow 6 (order; Move and Adjust push, a plain edit doesn't), `docs/data-model.md` (milestones: what `position` means), a note under `milestones-check-ins` settled 2 and 4 pointing here, `specs/README.md` (row 21 in the map), the brief's status line.

## Code style

As shared. The order function stays pure and is tested without the database:

```python
def placed_by_date(rows: list[models.Milestone], placed: models.Milestone) -> list[UUID]:
    """The goal's milestone ids with `placed` (upcoming, dated) put back just before the first
    upcoming dated milestone with a later date, or last."""
```

## Testing strategy

Through the test client against real Postgres, as shared, plus:

- Add: dated ones in date order whatever order they're added; an undated one last; a dated one added between Jan 1, *undated*, Mar 1 lands before Mar 1.
- Plain edit: an upcoming milestone's new date re-sorts it and no other; a line-only edit or a cleared date moves nothing; a not-yet one stays not yet, stays Next and pushes nothing; a hit one stays in place.
- `adjustMilestone`: not yet → upcoming, later dated ones pushed and capped at the deadline, the milestone stays Next; 409 on a hit one; 404 for another user's; sent twice, the second changes nothing.
- Reorder: an undated upcoming one moved before a dated upcoming one becomes Next; refused (409) for moving a dated one, moving anything past a hit or not-yet one, or putting an undated one before them; the current order is accepted.
- Next: an undated milestone placed first among the upcoming ones can be checked in; a not-yet one stays Next after a later milestone is dated earlier.
- The migration: a goal with hand-ordered dated milestones comes out in date order with its undated ones in their slots and hit ones first.
- The order function on its own, with ties and an empty upcoming part.

## Boundaries

- **Always:** as shared; update flow 6 and the data model in the same PR.
- **Ask first:** any schema change (none is planned); changing a settled front-end decision in 115.
- **Never:** re-sort at read time; move a hit or not-yet milestone except by checking in; push later dates from a plain edit.

## Success criteria

- [ ] Milestones are returned in the order above: dated upcoming ones by date, undated ones where they were put, hit and not-yet ones first.
- [ ] `reorderMilestones` moves undated upcoming milestones only; anything else is a 409.
- [ ] Next is the first milestone not hit; a not-yet one stays Next. Check-in stays on Next only.
- [ ] A plain edit re-sorts only the milestone edited, and only when it's upcoming and its date changed; it changes no status and pushes nothing.
- [ ] `adjustMilestone` does what Move and Adjust did; `updateMilestone` no longer does.
- [ ] Existing goals' milestones are put in date order by the migration.
- [ ] Tests, `openapi.json`, flow 6 and the data model updated; the four checks pass.

## Settled questions

Both settled by Jan, 2026-12-07, as recommended.

1. **The gap between the two PRs.** Once this merges, the front end's not-yet card still sends Move and Adjust as `updateMilestone`, which would no longer make the milestone upcoming: the card would stay until Keep is tapped. Accepted for the short gap before #115 (one user, the dev setup): one PR here, not two.
2. **Decision 3's rare out-of-order case.** Kept as written: Keep doesn't re-sort, so Next never moves to a different milestone on its own.

## As built

- **The order functions are in `app/milestones/order.py`** (`placed_by_date`, `reorder_allowed`), tested without the database in `tests/test_milestone_order.py`.
- **`UpdateMilestone` no longer touches the status;** `adjust` sets it with `SetMilestoneStatus`. No new query.
- **The migration needs no `set constraints`:** the position constraint is deferrable, so a single `update` is checked when it ends, as `SetMilestonePositions` already relies on. Its test (`tests/test_milestones_table.py`) runs the file's up block again over rows put out of order.
- **One existing test changed its expectations:** `test_any_week.py` added milestones out of date order and expected them to keep that order; they now sort.
