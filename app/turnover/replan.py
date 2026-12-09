"""Re-planning a week on request, and its undo (spec `replan`). Runs inside the caller's
transaction; the day comes in as an argument."""

from collections import Counter
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import Connection

from app.db import planner
from app.errors import NotAllowed
from app.planner import Shift, groups_of, replan
from app.users import lock_user
from app.weeks import OpenWeeks, leftover_from, open_weeks


def replan_week(
    connection: Connection, user_id: UUID, week: date, today: date, *, include_today: bool
) -> list[Shift]:
    """Places the app's own open recurring work in the week again, with the planner's rule,
    and returns what moved. Nothing placed by hand, done, fixed-day, carried over or before
    the first day changes."""
    owner = lock_user(connection, user_id)
    weeks = open_weeks(today, owner.planned_through_week, owner.closed_through_week)
    first = first_day(weeks, week, today, owner.wrapped_up_on, include_today=include_today)
    queries = planner.Querier(connection)
    candidates = list(queries.list_replan_candidates(user_id=user_id, week=week, first_day=first))
    if not candidates:
        return []
    current = {row.task_id: row.planned_day for row in candidates}
    others = [
        row
        for row in queries.list_week_places(user_id=user_id, week=week)
        if row.task_id not in current
    ]
    load = Counter(row.planned_day for row in others if row.planned_day is not None)
    context = [
        planner.ListPlacementContextRow(**row.model_dump(exclude={"planned_day"}))
        for row in candidates
    ]
    moves = replan(week, first, load, groups_of(context, others, week), current)
    for move in moves:
        queries.move_generated_task(
            day=move.to_day, task_id=move.task_id, user_id=user_id, week=week
        )
    return moves


def first_day(
    weeks: OpenWeeks,
    week: date,
    today: date,
    wrapped_up_on: date | None,
    *,
    include_today: bool,
) -> date:
    """The current week from tomorrow, or today if asked, and never before its first day:
    Monday, or the first day a wrap-up left; next week, once open, from its Monday. Any
    other week is refused."""
    if week == weeks.current:
        start = leftover_from(week, wrapped_up_on) or week
        return max(start, today if include_today else today + timedelta(days=1))
    if week == weeks.next and weeks.next_open:
        return week
    raise NotAllowed("Only this week, or next week once it's planned, can be re-planned.")


def undo_replan(
    connection: Connection, user_id: UUID, week: date, today: date, moves: list[Shift]
) -> None:
    """Puts back what a re-plan moved, as it returned it: each row only if it is still where
    the re-plan put it, open and not placed by hand since, and only onto the bank or a day of
    the week from today on. Anything else is left as it is."""
    lock_user(connection, user_id)
    last = week + timedelta(days=6)
    back = [move for move in moves if move.from_day is None or today <= move.from_day <= last]
    if not back:
        return
    planner.Querier(connection).undo_generated_moves(
        planner.UndoGeneratedMovesParams(
            to_bank=[move.from_day is None for move in back],
            task_ids=[move.task_id for move in back],
            from_days=[move.from_day or move.to_day for move in back],
            user_id=user_id,
            week=week,
            to_days=[move.to_day for move in back],
        )
    )
