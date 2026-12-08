"""A goal's sessions in the open weeks: made when the goal comes, when its target is raised
or it returns, and removed when its target is lowered (spec `week-turnover`)."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from tests.conftest import FixedClock
from tests.test_aspirations import audit_rows
from tests.test_check_off import check_off
from tests.test_goals import ZONE, create_goal, lifting, save_goal
from tests.test_milestones import page
from tests.test_task_moves import drop, place, to_bank
from tests.test_tasks import add_task

# Written when next week always opened at 6 p.m. on Sunday.
pytestmark = pytest.mark.usefixtures("sunday_opening")

WEEK = date(2026, 11, 16)
NEXT_WEEK = date(2026, 11, 23)
SATURDAY = datetime(2026, 11, 21, 17, 0, tzinfo=UTC)  # 10 a.m. in Denver
SUNDAY_EVENING = datetime(2026, 11, 23, 2, 0, tzinfo=UTC)  # 7 p.m. Sunday 22 Nov


@pytest.fixture
def tasks_client(client: TestClient) -> Iterator[TestClient]:
    client.headers["X-Time-Zone"] = ZONE
    yield client


def sessions(client: TestClient, week: date) -> list[Any]:
    tasks = client.get(f"/api/weeks/{week}").json()["tasks"]
    return [task for task in tasks if task["origin"] == "weeklyTarget"]


def set_target(client: TestClient, goal_id: str, sessions: int) -> None:
    response = client.put(
        f"/api/goals/{goal_id}/weekly-target",
        json={"kind": "count", "sessions": sessions, "unit": "lifting sessions"},
    )
    assert response.status_code == 200, response.text


def test_a_goal_made_midweek_has_its_sessions_placed_from_today(
    tasks_client: TestClient,
) -> None:
    create_goal(tasks_client, lifting())

    found = sessions(tasks_client, WEEK)

    # Made on Wednesday: three sessions over Wednesday to Sunday, one day apart.
    assert [task["plannedDay"] for task in found] == ["2026-11-18", "2026-11-19", "2026-11-20"]
    assert sessions(tasks_client, NEXT_WEEK) == []


def test_a_goal_made_on_saturday_has_two_sessions(
    tasks_client: TestClient, fixed_clock: FixedClock
) -> None:
    fixed_clock.instant = SATURDAY

    create_goal(tasks_client, lifting())

    assert len(sessions(tasks_client, WEEK)) == 2


def test_a_goal_made_on_sunday_evening_gets_one_session_today_and_next_weeks_full_target(
    tasks_client: TestClient, fixed_clock: FixedClock
) -> None:
    fixed_clock.instant = SUNDAY_EVENING

    create_goal(tasks_client, lifting())

    assert len(sessions(tasks_client, WEEK)) == 1  # its target starts this week, on Sunday
    assert len(sessions(tasks_client, NEXT_WEEK)) == 3


def test_raising_the_target_adds_a_session(tasks_client: TestClient) -> None:
    goal = create_goal(tasks_client, lifting())

    set_target(tasks_client, goal["id"], 4)

    assert len(sessions(tasks_client, WEEK)) == 4


def test_lowering_the_target_removes_the_last_open_session_bank_first(
    tasks_client: TestClient,
) -> None:
    goal = create_goal(tasks_client, lifting())
    first, second, third = sessions(tasks_client, WEEK)
    place(tasks_client, first["id"], date(2026, 11, 19))
    place(tasks_client, second["id"], date(2026, 11, 21))
    to_bank(tasks_client, third["id"])

    set_target(tasks_client, goal["id"], 2)

    left = sessions(tasks_client, WEEK)
    assert {task["id"] for task in left} == {first["id"], second["id"]}  # the bank one went

    set_target(tasks_client, goal["id"], 1)

    assert [task["id"] for task in sessions(tasks_client, WEEK)] == [first["id"]]  # latest day


def test_lowering_never_removes_a_done_or_set_aside_session(tasks_client: TestClient) -> None:
    goal = create_goal(tasks_client, lifting())
    done, *_ = sessions(tasks_client, WEEK)
    check_off(tasks_client, done["id"])

    set_target(tasks_client, goal["id"], 1)

    assert [task["id"] for task in sessions(tasks_client, WEEK)] == [done["id"]]


def test_a_target_lowered_then_raised_has_the_full_count(tasks_client: TestClient) -> None:
    goal = create_goal(tasks_client, lifting())
    set_target(tasks_client, goal["id"], 2)

    set_target(tasks_client, goal["id"], 4)  # the removed session's number doesn't block one

    assert len(sessions(tasks_client, WEEK)) == 4


def test_a_target_lowered_twice_parks_each_removed_session_apart(
    tasks_client: TestClient,
) -> None:
    goal = create_goal(tasks_client, lifting())
    set_target(tasks_client, goal["id"], 2)
    set_target(tasks_client, goal["id"], 3)

    set_target(tasks_client, goal["id"], 2)  # the second removed session takes a new number
    set_target(tasks_client, goal["id"], 3)

    assert len(sessions(tasks_client, WEEK)) == 3


def test_a_lowered_target_stays_lowered_when_the_week_is_read_again(
    tasks_client: TestClient,
) -> None:
    goal = create_goal(tasks_client, lifting())
    set_target(tasks_client, goal["id"], 2)

    tasks_client.get(f"/api/weeks/{WEEK}")

    assert len(sessions(tasks_client, WEEK)) == 2


def test_a_target_changed_on_sunday_evening_changes_both_weeks(
    tasks_client: TestClient, fixed_clock: FixedClock
) -> None:
    goal = create_goal(tasks_client, lifting())  # Wednesday: three sessions this week
    fixed_clock.instant = SUNDAY_EVENING
    tasks_client.get(f"/api/weeks/{NEXT_WEEK}")  # opens next week

    set_target(tasks_client, goal["id"], 2)

    assert len(sessions(tasks_client, WEEK)) == 2
    assert len(sessions(tasks_client, NEXT_WEEK)) == 2


def test_a_goal_paused_in_one_week_and_resumed_in_a_later_one_gets_that_weeks_sessions(
    tasks_client: TestClient, fixed_clock: FixedClock, connection: Connection
) -> None:
    goal = create_goal(tasks_client, lifting())
    tasks_client.post(f"/api/goals/{goal['id']}/pause")

    fixed_clock.instant = datetime(2026, 11, 25, 19, 0, tzinfo=UTC)  # Wednesday the 25th
    tasks_client.post(f"/api/goals/{goal['id']}/resume")

    assert len(sessions(tasks_client, NEXT_WEEK)) == 3
    old = connection.execute(
        text("select state from tasks where period_start = :week"), {"week": WEEK}
    ).all()
    assert {row.state for row in old} == {"lapsed"}
    assert not connection.execute(
        text(
            "select 1 from task_weeks where week = :week and outcome in ('lapsed', 'rolled_over')"
        ),
        {"week": WEEK},
    ).all()


# How many sessions fit (#70): the response that adds or changes a target says, so the phone
# can say "2 of 3 fit in what's left of this week".


def test_a_goal_made_midweek_says_all_its_sessions_fit(tasks_client: TestClient) -> None:
    assert save_goal(tasks_client, lifting())["sessionsThisWeek"] == 3


def test_a_goal_made_on_saturday_says_two_fit(
    tasks_client: TestClient, fixed_clock: FixedClock
) -> None:
    fixed_clock.instant = SATURDAY

    assert save_goal(tasks_client, lifting())["sessionsThisWeek"] == 2


def test_a_goal_made_on_sunday_evening_counts_this_weeks_one_session(
    tasks_client: TestClient, fixed_clock: FixedClock
) -> None:
    fixed_clock.instant = SUNDAY_EVENING

    assert save_goal(tasks_client, lifting())["sessionsThisWeek"] == 1


def test_a_goal_without_a_target_has_no_count(tasks_client: TestClient) -> None:
    body = lifting(type="oneOff")
    del body["weeklyTarget"]

    assert save_goal(tasks_client, body)["sessionsThisWeek"] is None


def test_a_raised_target_says_how_many_fit(
    tasks_client: TestClient, fixed_clock: FixedClock
) -> None:
    goal = create_goal(tasks_client, lifting())
    fixed_clock.instant = SATURDAY

    response = tasks_client.put(
        f"/api/goals/{goal['id']}/weekly-target",
        json={"kind": "count", "sessions": 5, "unit": "lifting sessions"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["sessionsThisWeek"] == 3


def test_a_lowered_target_counts_what_is_left(tasks_client: TestClient) -> None:
    goal = create_goal(tasks_client, lifting())

    response = tasks_client.put(
        f"/api/goals/{goal['id']}/weekly-target",
        json={"kind": "count", "sessions": 1, "unit": "lifting sessions"},
    )

    assert response.json()["sessionsThisWeek"] == 1


def test_a_done_session_still_counts(tasks_client: TestClient) -> None:
    goal = create_goal(tasks_client, lifting())
    done, *_ = sessions(tasks_client, WEEK)
    check_off(tasks_client, done["id"])

    response = tasks_client.put(
        f"/api/goals/{goal['id']}/weekly-target",
        json={"kind": "count", "sessions": 3, "unit": "lifting sessions"},
    )

    assert response.json()["sessionsThisWeek"] == 3


# The goal's page says the same all week (#81), so its Progress can.


def test_the_goal_page_says_two_fit_after_a_saturday_start(
    tasks_client: TestClient, fixed_clock: FixedClock
) -> None:
    fixed_clock.instant = SATURDAY
    goal = create_goal(tasks_client, lifting())

    assert page(tasks_client, goal["id"])["sessionsThisWeek"] == 2


def test_the_goal_page_counts_a_sunday_evening_start_as_one(
    tasks_client: TestClient, fixed_clock: FixedClock
) -> None:
    fixed_clock.instant = SUNDAY_EVENING
    goal = create_goal(tasks_client, lifting())

    assert page(tasks_client, goal["id"])["sessionsThisWeek"] == 1


def test_a_dropped_session_still_counts_as_one_that_fit(tasks_client: TestClient) -> None:
    goal = create_goal(tasks_client, lifting())
    dropped, *_ = sessions(tasks_client, WEEK)
    assert drop(tasks_client, dropped["id"]).status_code == 200

    assert page(tasks_client, goal["id"])["sessionsThisWeek"] == 3
    response = tasks_client.put(
        f"/api/goals/{goal['id']}/weekly-target",
        json={"kind": "count", "sessions": 4, "unit": "lifting sessions"},
    )
    assert response.json()["sessionsThisWeek"] == 4


def test_a_deleted_session_leaves_the_count(tasks_client: TestClient) -> None:
    goal = create_goal(tasks_client, lifting())
    deleted, *_ = sessions(tasks_client, WEEK)
    assert tasks_client.delete(f"/api/tasks/{deleted['id']}").status_code == 204

    assert page(tasks_client, goal["id"])["sessionsThisWeek"] == 2  # as if never made


def test_a_paused_goal_has_no_count(tasks_client: TestClient) -> None:
    goal = create_goal(tasks_client, lifting())
    assert tasks_client.post(f"/api/goals/{goal['id']}/pause").status_code == 200

    assert page(tasks_client, goal["id"])["sessionsThisWeek"] is None
    response = tasks_client.put(
        f"/api/goals/{goal['id']}/weekly-target",
        json={"kind": "count", "sessions": 4, "unit": "lifting sessions"},
    )
    assert response.json()["sessionsThisWeek"] is None


def titles(client: TestClient, week: date) -> list[str]:
    return [task["title"] for task in sessions(client, week)]


RUNNING = {"kind": "amount", "sessions": 2, "amount": 25, "unit": "miles"}


def test_a_count_goals_sessions_are_named_after_its_unit(tasks_client: TestClient) -> None:
    create_goal(tasks_client, lifting())

    assert titles(tasks_client, WEEK) == ["Lifting session"] * 3


def test_an_amount_goals_sessions_are_named_after_the_goal(tasks_client: TestClient) -> None:
    create_goal(tasks_client, lifting(label="Run: 10k", weeklyTarget=RUNNING))

    assert titles(tasks_client, WEEK) == ["Run: 10k"] * 2


def test_a_week_opened_on_sunday_evening_names_its_sessions_after_the_unit(
    tasks_client: TestClient, fixed_clock: FixedClock
) -> None:
    create_goal(tasks_client, lifting())
    fixed_clock.instant = SUNDAY_EVENING

    assert titles(tasks_client, NEXT_WEEK) == ["Lifting session"] * 3


def test_a_raised_targets_new_session_is_named_after_the_unit(tasks_client: TestClient) -> None:
    goal = create_goal(tasks_client, lifting())

    set_target(tasks_client, goal["id"], 4)

    assert titles(tasks_client, WEEK) == ["Lifting session"] * 4


def change_target(client: TestClient, goal_id: str, target: dict[str, Any]) -> None:
    response = client.put(f"/api/goals/{goal_id}/weekly-target", json=target)
    assert response.status_code == 200, response.text


GYM = {"kind": "count", "sessions": 3, "unit": "gym sessions"}


def test_a_new_unit_renames_the_open_sessions(tasks_client: TestClient) -> None:
    goal = create_goal(tasks_client, lifting())

    change_target(tasks_client, goal["id"], GYM)

    assert titles(tasks_client, WEEK) == ["Gym session"] * 3


def test_a_new_unit_leaves_done_dropped_and_renamed_sessions_alone(
    tasks_client: TestClient, connection: Connection
) -> None:
    goal = create_goal(tasks_client, lifting(weeklyTarget=GYM | {"sessions": 4}))
    ids = [task["id"] for task in sessions(tasks_client, WEEK)]
    first, second, third, _ = ids
    check_off(tasks_client, first)
    assert drop(tasks_client, second).status_code == 200
    connection.execute(text("update tasks set title = 'Heavy day' where id = :id"), {"id": third})

    change_target(tasks_client, goal["id"], {"kind": "count", "sessions": 4, "unit": "lifts"})

    found: dict[str, str] = dict(
        connection.execute(
            text("select id::text, title from tasks where id::text = any(:ids)"), {"ids": ids}
        ).all()
    )
    assert [found[task_id] for task_id in ids] == [
        "Gym session",
        "Gym session",
        "Heavy day",
        "Lift",
    ]


def test_a_unit_changed_on_sunday_evening_renames_both_weeks(
    tasks_client: TestClient, fixed_clock: FixedClock
) -> None:
    goal = create_goal(tasks_client, lifting())
    fixed_clock.instant = SUNDAY_EVENING

    change_target(tasks_client, goal["id"], GYM)

    assert titles(tasks_client, WEEK) == ["Gym session"] * 3
    assert titles(tasks_client, NEXT_WEEK) == ["Gym session"] * 3


def test_count_to_amount_and_back_renames_the_open_sessions(tasks_client: TestClient) -> None:
    goal = create_goal(tasks_client, lifting(label="Run: 10k", weeklyTarget=GYM))

    change_target(tasks_client, goal["id"], RUNNING | {"sessions": 3})
    assert titles(tasks_client, WEEK) == ["Run: 10k"] * 3

    change_target(tasks_client, goal["id"], {"kind": "count", "sessions": 3, "unit": "runs"})
    assert titles(tasks_client, WEEK) == ["Run"] * 3


def test_renaming_sessions_is_audited_as_setting_the_target(
    tasks_client: TestClient, connection: Connection
) -> None:
    goal = create_goal(tasks_client, lifting())
    session = sessions(tasks_client, WEEK)[0]

    change_target(tasks_client, goal["id"], GYM)

    assert [row.action for row in audit_rows(connection, session["id"])] == [
        "create goal",
        "set weekly target",
    ]


def rename_goal(client: TestClient, goal: dict[str, Any], label: str) -> None:
    edit = {"label": label, "measurableLine": goal["measurableLine"]}
    response = client.patch(f"/api/goals/{goal['id']}", json=edit)
    assert response.status_code == 200, response.text


def test_renaming_an_amount_goal_renames_its_open_sessions(
    tasks_client: TestClient, connection: Connection
) -> None:
    goal = create_goal(tasks_client, lifting(label="Run: 10k", weeklyTarget=RUNNING))
    first, second = (task["id"] for task in sessions(tasks_client, WEEK))
    check_off(tasks_client, first)

    rename_goal(tasks_client, goal, "Run: 10k under 50")

    found = {task["id"]: task["title"] for task in sessions(tasks_client, WEEK)}
    assert found == {first: "Run: 10k", second: "Run: 10k under 50"}
    assert [row.action for row in audit_rows(connection, second)] == ["create goal", "update goal"]


def test_renaming_a_count_goal_leaves_its_sessions_alone(tasks_client: TestClient) -> None:
    goal = create_goal(tasks_client, lifting())

    rename_goal(tasks_client, goal, "Be stronger")

    assert titles(tasks_client, WEEK) == ["Lifting session"] * 3


def test_renaming_an_amount_goal_on_sunday_evening_renames_both_weeks(
    tasks_client: TestClient, fixed_clock: FixedClock
) -> None:
    goal = create_goal(tasks_client, lifting(label="Run: 10k", weeklyTarget=RUNNING))
    fixed_clock.instant = SUNDAY_EVENING

    rename_goal(tasks_client, goal, "Run")

    assert titles(tasks_client, WEEK) == ["Run"] * 2
    assert titles(tasks_client, NEXT_WEEK) == ["Run"] * 2


def test_a_new_unit_leaves_a_task_added_by_hand_under_the_goal_alone(
    tasks_client: TestClient,
) -> None:
    goal = create_goal(tasks_client, lifting())
    add_task(tasks_client, title="Lifting session", goalId=goal["id"])

    change_target(tasks_client, goal["id"], GYM)

    week = tasks_client.get(f"/api/weeks/{WEEK}").json()["tasks"]
    by_hand = [task["title"] for task in week if task["origin"] == "byHand"]
    assert by_hand == ["Lifting session"]
    assert titles(tasks_client, WEEK) == ["Gym session"] * 3
