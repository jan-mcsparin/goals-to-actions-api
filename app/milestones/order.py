"""The milestone timeline's order (spec `milestone-order`). Hit and not-yet milestones come
first, in the order they were checked in; then the upcoming ones, where a dated one is placed by
its date and an undated one where the person put it. Pure: rows in, an id order out."""

from collections.abc import Sequence
from uuid import UUID

from app.db import models


def placed_by_date(rows: Sequence[models.Milestone], placed_id: UUID) -> list[UUID]:
    """The goal's milestone ids with `placed` (upcoming, dated) put back just before the first
    upcoming dated milestone with a later date, or last. Nothing else moves."""
    ordered = sorted(rows, key=lambda row: row.position)
    placed = next(row for row in ordered if row.id == placed_id)
    others = [row for row in ordered if row.id != placed_id]
    upcoming_from = next(
        (index for index, row in enumerate(others) if row.status == "upcoming"), len(others)
    )
    at = next(
        (
            index
            for index, row in enumerate(others)
            if index >= upcoming_from
            and row.target_date is not None
            and placed.target_date is not None
            and row.target_date > placed.target_date
        ),
        len(others),
    )
    return [row.id for row in others[:at]] + [placed.id] + [row.id for row in others[at:]]


def reorder_allowed(rows: Sequence[models.Milestone], ids: Sequence[UUID]) -> bool:
    """Whether `ids`, every milestone of the goal once, only moves undated upcoming milestones
    among the upcoming ones: hit and not-yet ones keep their places, and dated upcoming ones
    keep their order."""
    ordered = sorted(rows, key=lambda row: row.position)
    checked_in = [row.id for row in ordered if row.status != "upcoming"]
    if list(ids[: len(checked_in)]) != checked_in:
        return False
    by_id = {row.id: row for row in ordered}
    dated = [row.id for row in ordered if row.status == "upcoming" and row.target_date]
    return [i for i in ids if by_id[i].status == "upcoming" and by_id[i].target_date] == dated
