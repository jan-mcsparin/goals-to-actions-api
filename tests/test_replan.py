"""Re-planning a week on request, and its undo (spec `replan`)."""

from datetime import date
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from app.config import FIXED_USER_ID
from app.db import planner
from app.turnover.replan import first_day
from app.turnover.rules import catch_up
from app.weeks import OpenWeeks
from tests.conftest import FixedClock
from tests.test_goals import ZONE, create_goal, lifting
from tests.test_open_week import NEXT_WEEK, WEEK, at, reset_markers
from tests.test_planner import days, nov
from tests.test_recurring_items import create as create_item
from tests.test_recurring_items import item

pytestmark = pytest.mark.usefixtures("sunday_opening")


@pytest.fixture
def planner_client(client: TestClient) -> TestClient:
    client.headers["X-Time-Zone"] = ZONE
    return client


@pytest.fixture
def opened(planner_client: TestClient, connection: Connection) -> Connection:
    """This week opened on Wednesday 18 Nov, as in `test_planner`: Trash on the 18th (its
    Tuesday has passed), Stretch on the 19th and 21st, Lifting sessions on the 20th, 21st
    and 22nd."""
    create_goal(planner_client, lifting())
    create_item(planner_client, item(startsOn="2026-11-01"))
    stretch = {"kind": "flexible", "times": 2, "period": "week"}
    create_item(planner_client, item(name="Stretch", schedule=stretch, startsOn="2026-11-01"))
    connection.execute(text("update goals set start_date = '2026-11-01'"))
    connection.execute(text("delete from task_weeks"))
    connection.execute(text("delete from tasks"))
    reset_markers(connection)
    catch_up(connection, FIXED_USER_ID, at(nov(18), 12))
    return connection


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


def undo_rows(connection: Connection, *moves: tuple[UUID, date | None, date]) -> int:
    """`UndoGeneratedMoves` over (task, from, to) moves; `None` for from is the bank."""
    return planner.Querier(connection).undo_generated_moves(
        planner.UndoGeneratedMovesParams(
            to_bank=[from_day is None for _, from_day, _ in moves],
            task_ids=[task_id for task_id, _, _ in moves],
            from_days=[from_day or to_day for _, from_day, to_day in moves],
            user_id=FIXED_USER_ID,
            week=WEEK,
            to_days=[to_day for _, _, to_day in moves],
        )
    )


def test_moving_and_undoing_skip_a_row_placed_by_hand(opened: Connection) -> None:
    queries = planner.Querier(opened)
    session = task_on(opened, "Lifting session", nov(20))

    moved = queries.move_generated_task(
        day=nov(19), task_id=session, user_id=FIXED_USER_ID, week=WEEK
    )
    undone_elsewhere = undo_rows(opened, (session, nov(20), nov(22)))
    opened.execute(
        text("update task_weeks set placed_by_hand = true where task_id = :id"), {"id": session}
    )
    undone_by_hand = undo_rows(opened, (session, nov(20), nov(19)))
    moved_by_hand = queries.move_generated_task(
        day=nov(21), task_id=session, user_id=FIXED_USER_ID, week=WEEK
    )

    assert (moved, undone_elsewhere, undone_by_hand, moved_by_hand) == (1, 0, 0, 0)


def test_one_undo_puts_rows_back_on_their_days_and_in_the_bank(opened: Connection) -> None:
    to_bank = task_on(opened, "Lifting session", nov(20))
    to_a_day = task_on(opened, "Lifting session", nov(22))

    undone = undo_rows(opened, (to_bank, None, nov(20)), (to_a_day, nov(19), nov(22)))

    assert undone == 2
    found = candidates(opened, nov(19))
    assert (found[to_bank], found[to_a_day]) == (None, nov(19))


# The route, through the client: Wednesday 18 Nov, the week opened as `opened` says.


def replan_week(
    client: TestClient, week: date = WEEK, *, include_today: bool = False
) -> dict[str, Any]:
    response = client.post(
        f"/api/weeks/{week.isoformat()}/replan", json={"includeToday": include_today}
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def moves_of(body: dict[str, Any]) -> set[tuple[str, str | None, str]]:
    return {(move["taskId"], move["fromDay"], move["toDay"]) for move in body["moves"]}


def set_day(
    connection: Connection, task_id: UUID, day: date | None, *, by_hand: bool = False
) -> None:
    connection.execute(
        text(
            "update task_weeks set planned_day = :day, placed_by_hand = :by_hand"
            " where task_id = :id"
        ),
        {"day": day, "by_hand": by_hand, "id": task_id},
    )


def test_a_week_already_as_the_rule_puts_it_needs_nothing_moved(
    opened: Connection, planner_client: TestClient
) -> None:
    before = days(opened, WEEK)

    body = replan_week(planner_client)

    assert body["moves"] == []
    assert body["week"]["week"] == WEEK.isoformat()
    assert days(opened, WEEK) == before


def test_re_planning_moves_only_the_apps_own_work_and_keeps_a_hand_move(
    opened: Connection, planner_client: TestClient
) -> None:
    stretch = task_on(opened, "Stretch", nov(19))
    set_day(opened, stretch, nov(22), by_hand=True)
    other_stretch = task_on(opened, "Stretch", nov(21))
    sunday_session = task_on(opened, "Lifting session", nov(22))

    body = replan_week(planner_client)

    assert moves_of(body) == {
        (str(other_stretch), "2026-11-21", "2026-11-19"),
        (str(sunday_session), "2026-11-22", "2026-11-19"),
    }
    placed = days(opened, WEEK)
    assert placed["Take out the trash"] == [nov(18)]
    assert sorted(placed["Stretch"], key=str) == [nov(19), nov(22)]
    assert sorted(placed["Lifting session"], key=str) == [nov(19), nov(20), nov(21)]


def test_today_changes_only_when_asked(opened: Connection, planner_client: TestClient) -> None:
    session = task_on(opened, "Lifting session", nov(22))
    set_day(opened, session, nov(18))

    from_tomorrow = replan_week(planner_client)
    assert session not in {move["taskId"] for move in from_tomorrow["moves"]}
    assert task_on(opened, "Lifting session", nov(18)) == session

    with_today = replan_week(planner_client, include_today=True)
    assert (str(session), "2026-11-18") in {
        (move["taskId"], move["fromDay"]) for move in with_today["moves"]
    }


def test_a_session_in_the_bank_is_placed(opened: Connection, planner_client: TestClient) -> None:
    session = task_on(opened, "Lifting session", nov(22))
    set_day(opened, session, None)

    body = replan_week(planner_client)

    assert moves_of(body) == {(str(session), None, "2026-11-22")}


def test_nothing_missed_comes_back_and_nothing_goes_before_tomorrow(
    opened: Connection, planner_client: TestClient
) -> None:
    session = task_on(opened, "Lifting session", nov(20))
    set_day(opened, session, nov(16))

    body = replan_week(planner_client)

    assert all(move["toDay"] >= "2026-11-19" for move in body["moves"])
    assert task_on(opened, "Lifting session", nov(16)) == session


def test_next_week_once_planned_is_re_planned_whole_and_this_week_is_untouched(
    opened: Connection, planner_client: TestClient
) -> None:
    response = planner_client.post(f"/api/weeks/{NEXT_WEEK.isoformat()}/open")
    assert response.status_code == 200, response.text
    opened.execute(
        text(
            "update task_weeks set planned_day = :monday from tasks where tasks.id = task_id"
            " and tasks.title = 'Lifting session' and task_weeks.week = :week"
        ),
        {"monday": NEXT_WEEK, "week": NEXT_WEEK},
    )
    this_week = days(opened, WEEK)

    body = replan_week(planner_client, NEXT_WEEK)

    # All three were on Monday; the rule spreads them from the lightest start, as at opening.
    assert len(body["moves"]) == 3
    assert len(set(days(opened, NEXT_WEEK)["Lifting session"])) == 3
    assert days(opened, WEEK) == this_week


@pytest.mark.parametrize("week", [NEXT_WEEK, date(2026, 11, 30), date(2026, 11, 9)])
def test_only_this_week_or_a_planned_next_week_can_be_re_planned(
    opened: Connection, planner_client: TestClient, week: date
) -> None:
    response = planner_client.post(f"/api/weeks/{week.isoformat()}/replan", json={})

    assert response.status_code == 409, response.text


def test_on_sunday_from_tomorrow_moves_nothing(
    opened: Connection, planner_client: TestClient, fixed_clock: FixedClock
) -> None:
    session = task_on(opened, "Lifting session", nov(20))
    set_day(opened, session, nov(22))
    fixed_clock.instant = at(nov(22), 12)

    assert replan_week(planner_client)["moves"] == []


def test_the_first_day_reaches_back_over_the_days_a_wrap_up_left() -> None:
    # Wrapped up on Thursday 19 Nov: the current week is the 23rd's, and today is a leftover day.
    weeks = OpenWeeks(current=NEXT_WEEK, next_open=False)

    def first(today: date, *, include_today: bool) -> date:
        return first_day(weeks, NEXT_WEEK, today, nov(19), include_today=include_today)

    assert first(nov(19), include_today=True) == nov(19)
    assert first(nov(19), include_today=False) == nov(20)
    assert first_day(weeks, NEXT_WEEK, nov(19), None, include_today=True) == NEXT_WEEK


def wrap_up_thursday(planner_client: TestClient, fixed_clock: FixedClock) -> None:
    """Thursday 19 Nov: next week planned, then this week wrapped up. Its Thursday to Sunday
    now belong to the week of the 23rd, with nothing placed on them."""
    fixed_clock.instant = at(nov(19), 12)
    for path in (f"{NEXT_WEEK.isoformat()}/open", f"{WEEK.isoformat()}/wrap-up"):
        response = planner_client.post(f"/api/weeks/{path}")
        assert response.status_code == 200, response.text


@pytest.mark.parametrize(("include_today", "first"), [(False, nov(20)), (True, nov(19))])
def test_after_a_thursday_wrap_up_re_planning_reaches_the_leftover_days(
    opened: Connection,
    planner_client: TestClient,
    fixed_clock: FixedClock,
    include_today: bool,
    first: date,
) -> None:
    wrap_up_thursday(planner_client, fixed_clock)
    before = days(opened, NEXT_WEEK)["Lifting session"]
    assert all(day is not None and day >= NEXT_WEEK for day in before)

    body = replan_week(planner_client, NEXT_WEEK, include_today=include_today)

    placed = days(opened, NEXT_WEEK)
    sessions = placed["Lifting session"]
    assert len(sessions) == len(set(sessions)) == 3
    assert min(move["toDay"] for move in body["moves"]) >= first.isoformat()
    # Each day the wrap-up left, from the first, gets one; the rest go from Monday.
    on_days = [day for found in placed.values() for day in found if day is not None]
    for n in range((NEXT_WEEK - first).days):
        assert on_days.count(date.fromordinal(first.toordinal() + n)) == 1
    assert all(day is not None and day >= first for day in placed["Stretch"])
    assert len(set(placed["Stretch"])) == len(placed["Stretch"])
    assert body["week"]["days"][0]["day"] == "2026-11-19"


def test_after_a_wrap_up_the_weeks_counts_read_the_same_once_re_planned(
    opened: Connection, planner_client: TestClient, fixed_clock: FixedClock
) -> None:
    wrap_up_thursday(planner_client, fixed_clock)
    before = planner_client.get(f"/api/weeks/{NEXT_WEEK.isoformat()}").json()

    after = replan_week(planner_client, NEXT_WEEK)["week"]

    assert after["goals"] == before["goals"]
    assert after["counts"] == before["counts"]


def test_after_a_wrap_up_undo_puts_back_what_re_planning_moved(
    opened: Connection, planner_client: TestClient, fixed_clock: FixedClock
) -> None:
    wrap_up_thursday(planner_client, fixed_clock)
    before = sorted_days(opened, NEXT_WEEK)
    body = replan_week(planner_client, NEXT_WEEK)
    assert body["moves"] != []

    undo(planner_client, body["moves"], NEXT_WEEK)

    assert sorted_days(opened, NEXT_WEEK) == before


def sorted_days(connection: Connection, week: date) -> dict[str, list[date | None]]:
    """`days`, each title's days in order: tasks that share a number come in any order."""
    return {title: sorted(found, key=str) for title, found in days(connection, week).items()}


def test_re_planning_is_audited(opened: Connection, planner_client: TestClient) -> None:
    set_day(opened, task_on(opened, "Lifting session", nov(22)), None)

    replan_week(planner_client)

    actions = opened.execute(
        text("select count(*) from audit_log where action = 're-plan week'")
    ).scalar_one()
    assert actions > 0


def test_sent_again_nothing_more_moves_and_the_answer_says_so(
    opened: Connection, planner_client: TestClient
) -> None:
    set_day(opened, task_on(opened, "Lifting session", nov(22)), None)
    first = replan_week(planner_client)
    after_first = days(opened, WEEK)

    second = replan_week(planner_client)

    assert first["moves"] != []
    assert second["moves"] == []
    assert second["week"] == first["week"]
    assert days(opened, WEEK) == after_first


# Undo.


def undo(client: TestClient, moves: list[dict[str, Any]], week: date = WEEK) -> dict[str, Any]:
    response = client.post(f"/api/weeks/{week.isoformat()}/replan/undo", json={"moves": moves})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def crowded(connection: Connection) -> None:
    """A Stretch moved by hand to Sunday, so re-planning moves the other and a session."""
    set_day(connection, task_on(connection, "Stretch", nov(19)), nov(22), by_hand=True)


def test_undo_puts_everything_back(opened: Connection, planner_client: TestClient) -> None:
    crowded(opened)
    before = days(opened, WEEK)
    moves = replan_week(planner_client)["moves"]
    assert days(opened, WEEK) != before

    body = undo(planner_client, moves)

    assert days(opened, WEEK) == before
    assert body["week"] == WEEK.isoformat()


def test_undo_leaves_what_the_person_has_changed_since(
    opened: Connection, planner_client: TestClient
) -> None:
    crowded(opened)
    moves = replan_week(planner_client)["moves"]
    stretch, session = (UUID(move["taskId"]) for move in moves)
    set_day(opened, stretch, nov(20), by_hand=True)
    opened.execute(
        text("update task_weeks set outcome = 'done' where task_id = :id"), {"id": session}
    )

    undo(planner_client, moves)

    assert task_on(opened, "Stretch", nov(20)) == stretch
    assert task_on(opened, "Lifting session", nov(19)) == session


def test_undo_never_puts_a_task_on_a_day_before_today(
    opened: Connection, planner_client: TestClient
) -> None:
    session = task_on(opened, "Lifting session", nov(20))
    move = {"taskId": str(session), "fromDay": "2026-11-16", "toDay": "2026-11-20"}

    undo(planner_client, [move])

    assert task_on(opened, "Lifting session", nov(20)) == session


def test_undo_sent_twice_changes_nothing_more(
    opened: Connection, planner_client: TestClient
) -> None:
    crowded(opened)
    moves = replan_week(planner_client)["moves"]
    first = undo(planner_client, moves)
    after_first = days(opened, WEEK)

    second = undo(planner_client, moves)

    assert second == first
    assert days(opened, WEEK) == after_first


def test_undo_naming_a_task_that_isnt_there_changes_nothing(
    opened: Connection, planner_client: TestClient
) -> None:
    before = days(opened, WEEK)
    move = {"taskId": str(uuid4()), "fromDay": None, "toDay": "2026-11-20"}

    undo(planner_client, [move])

    assert days(opened, WEEK) == before


def test_undo_is_audited(opened: Connection, planner_client: TestClient) -> None:
    crowded(opened)
    undo(planner_client, replan_week(planner_client)["moves"])

    actions = opened.execute(
        text("select count(*) from audit_log where action = 'undo re-plan'")
    ).scalar_one()
    assert actions > 0
