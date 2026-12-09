"""Re-planning a week on request, and its undo (spec `replan`)."""

from datetime import date
from uuid import UUID

import pytest
from sqlalchemy import Connection, text

from app.config import FIXED_USER_ID
from app.db import planner
from app.turnover.rules import catch_up
from tests.test_open_week import WEEK, at
from tests.test_planner import nov, planner_client, work  # noqa: F401  (fixtures)

pytestmark = pytest.mark.usefixtures("sunday_opening")


@pytest.fixture
def opened(work: Connection) -> Connection:  # noqa: F811
    """This week opened on Wednesday 18 Nov: Trash on the 18th (its Tuesday has passed),
    Stretch on the 19th and 21st, Lifting sessions on the 20th, 21st and 22nd."""
    catch_up(work, FIXED_USER_ID, at(nov(18), 12))
    return work


def task_on(connection: Connection, title: str, day: date) -> UUID:
    found: UUID = connection.execute(
        text(
            "select tasks.id from tasks join task_weeks on task_weeks.task_id = tasks.id"
            " where tasks.title = :title and task_weeks.planned_day = :day"
        ),
        {"title": title, "day": day},
    ).scalar_one()
    return found


def candidates(connection: Connection, first_day: date) -> dict[UUID, date | None]:
    rows = planner.Querier(connection).list_replan_candidates(
        user_id=FIXED_USER_ID, week=WEEK, first_day=first_day
    )
    return {row.task_id: row.planned_day for row in rows}


def test_candidates_are_the_apps_open_recurring_work_ahead(opened: Connection) -> None:
    found = candidates(opened, nov(19))

    assert sorted(found.values(), key=str) == [nov(19), nov(20), nov(21), nov(21), nov(22)]


def test_a_fixed_day_task_is_never_a_candidate(opened: Connection) -> None:
    trash = task_on(opened, "Take out the trash", nov(18))

    assert trash not in candidates(opened, nov(18))


def test_days_before_the_first_day_are_left_alone(opened: Connection) -> None:
    stretch = task_on(opened, "Stretch", nov(19))

    assert stretch not in candidates(opened, nov(20))
    assert stretch in candidates(opened, nov(19))


def test_hand_placed_done_and_carried_over_rows_are_not_candidates(opened: Connection) -> None:
    by_hand = task_on(opened, "Lifting session", nov(20))
    done = task_on(opened, "Lifting session", nov(22))
    carried = task_on(opened, "Stretch", nov(21))
    opened.execute(
        text("update task_weeks set placed_by_hand = true where task_id = :id"), {"id": by_hand}
    )
    opened.execute(text("update task_weeks set outcome = 'done' where task_id = :id"), {"id": done})
    opened.execute(
        text(
            "insert into task_weeks (id, user_id, task_id, week, outcome)"
            " values (gen_random_uuid(), :user_id, :id, :week, 'rolled_over')"
        ),
        {"user_id": FIXED_USER_ID, "id": carried, "week": nov(9)},
    )

    found = candidates(opened, nov(19))

    assert {by_hand, done, carried}.isdisjoint(found)
    assert len(found) == 2


def test_a_candidate_in_the_bank_is_listed_with_no_day(opened: Connection) -> None:
    session = task_on(opened, "Lifting session", nov(22))
    opened.execute(
        text("update task_weeks set planned_day = null where task_id = :id"), {"id": session}
    )

    assert candidates(opened, nov(19))[session] is None


def test_moving_and_undoing_skip_a_row_placed_by_hand(opened: Connection) -> None:
    queries = planner.Querier(opened)
    session = task_on(opened, "Lifting session", nov(20))

    moved = queries.move_generated_task(
        day=nov(19), task_id=session, user_id=FIXED_USER_ID, week=WEEK
    )
    undone_elsewhere = queries.undo_generated_move(
        planner.UndoGeneratedMoveParams(
            from_day=nov(20), task_id=session, user_id=FIXED_USER_ID, week=WEEK, to_day=nov(22)
        )
    )
    opened.execute(
        text("update task_weeks set placed_by_hand = true where task_id = :id"), {"id": session}
    )
    undone_by_hand = queries.undo_generated_move(
        planner.UndoGeneratedMoveParams(
            from_day=nov(20), task_id=session, user_id=FIXED_USER_ID, week=WEEK, to_day=nov(19)
        )
    )
    moved_by_hand = queries.move_generated_task(
        day=nov(21), task_id=session, user_id=FIXED_USER_ID, week=WEEK
    )

    assert (moved, undone_elsewhere, undone_by_hand, moved_by_hand) == (1, 0, 0, 0)


def test_undo_puts_a_row_back_in_the_bank(opened: Connection) -> None:
    session = task_on(opened, "Lifting session", nov(20))

    undone = planner.Querier(opened).undo_generated_move(
        planner.UndoGeneratedMoveParams(
            from_day=None, task_id=session, user_id=FIXED_USER_ID, week=WEEK, to_day=nov(20)
        )
    )

    assert undone == 1
    assert candidates(opened, nov(19))[session] is None
