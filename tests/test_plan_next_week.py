"""planNextWeek: the person opens next week on any day of the current week (spec
`plan-next-week`). The clock is pinned to Wednesday 18 Nov 2026."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from app.config import FIXED_USER_ID
from tests.conftest import FixedClock
from tests.test_goals import ZONE, create_goal, lifting
from tests.test_item_edits import edit
from tests.test_recurring_items import create, item

WEEK = date(2026, 11, 16)
NEXT_WEEK = date(2026, 11, 23)
WEDNESDAY = "2026-11-18"


@pytest.fixture
def plan_client(client: TestClient) -> Iterator[TestClient]:
    client.headers["X-Time-Zone"] = ZONE
    yield client


def plan_next_week(client: TestClient, week: date = NEXT_WEEK) -> Any:
    return client.post(f"/api/weeks/{week}/open")


def weekly(name: str, weekday: str) -> dict[str, Any]:
    return item(name=name, schedule={"kind": "weekly", "weekday": weekday}, startsOn=WEDNESDAY)


def read(client: TestClient, week: date) -> Any:
    return client.get(f"/api/weeks/{week}").json()


def test_opened_on_wednesday_next_week_holds_its_recurring_work_placed(
    plan_client: TestClient,
) -> None:
    create(plan_client, weekly("Take out the trash", "tuesday"))
    assert read(plan_client, NEXT_WEEK)["status"] == "notOpen"

    response = plan_next_week(plan_client)

    assert response.status_code == 200, response.text
    week = response.json()
    assert (week["week"], week["status"], week["nextWeekOpen"]) == (
        NEXT_WEEK.isoformat(),
        "open",
        True,
    )
    assert [(task["title"], task["plannedDay"]) for task in week["tasks"]] == [
        ("Take out the trash", "2026-11-24")
    ]


def test_this_week_is_untouched(plan_client: TestClient) -> None:
    create(plan_client, weekly("Water the plants", "friday"))
    before = read(plan_client, WEEK)

    plan_next_week(plan_client)

    after = read(plan_client, WEEK)
    assert after["tasks"] == before["tasks"]
    assert (before["nextWeekOpen"], after["nextWeekOpen"]) == (False, True)


def test_planned_on_is_the_day_it_was_opened_for_next_week_only(plan_client: TestClient) -> None:
    assert plan_next_week(plan_client).json()["plannedOn"] == WEDNESDAY
    assert read(plan_client, NEXT_WEEK)["plannedOn"] == WEDNESDAY
    assert read(plan_client, WEEK)["plannedOn"] is None


def test_before_it_is_planned_there_is_no_planned_on(plan_client: TestClient) -> None:
    assert read(plan_client, NEXT_WEEK)["plannedOn"] is None


def test_sent_twice_the_week_is_returned_as_it_is(plan_client: TestClient) -> None:
    create(plan_client, weekly("Take out the trash", "tuesday"))
    first = plan_next_week(plan_client).json()

    second = plan_next_week(plan_client)

    assert second.status_code == 200
    assert second.json() == first


@pytest.mark.parametrize("week", [WEEK, date(2026, 11, 30), date(2026, 11, 9)])
def test_any_week_but_next_is_refused(plan_client: TestClient, week: date) -> None:
    response = plan_next_week(plan_client, week)

    assert response.status_code == 409
    assert read(plan_client, NEXT_WEEK)["status"] == "notOpen"


def test_it_is_in_the_audit_log(plan_client: TestClient, connection: Connection) -> None:
    plan_next_week(plan_client)

    actions = connection.execute(text("select action from audit_log where action is not null"))
    assert "plan next week" in [row.action for row in actions]


# The setting: when an unplanned next week opens on its own. Moments in Denver (UTC-7).
FRIDAY_EVENING = datetime(2026, 11, 21, 1, 0, tzinfo=UTC)
SATURDAY_MORNING = datetime(2026, 11, 21, 14, 0, tzinfo=UTC)
SATURDAY_NOON = datetime(2026, 11, 21, 19, 0, tzinfo=UTC)
SUNDAY_EVENING = datetime(2026, 11, 23, 1, 0, tzinfo=UTC)
SUNDAY_NIGHT = datetime(2026, 11, 23, 6, 0, tzinfo=UTC)
MONDAY_MORNING = datetime(2026, 11, 23, 15, 0, tzinfo=UTC)
A_MINUTE = timedelta(minutes=1)


def choose(client: TestClient, when: str) -> None:
    response = client.put("/api/settings/plan-next-week", json={"planNextWeek": when})
    assert response.status_code == 200, response.text


def test_by_default_sunday_night_opens_nothing_and_monday_opens_the_week(
    plan_client: TestClient, fixed_clock: FixedClock
) -> None:
    fixed_clock.instant = SUNDAY_NIGHT
    assert read(plan_client, NEXT_WEEK)["status"] == "notOpen"

    fixed_clock.instant = MONDAY_MORNING
    week = read(plan_client, NEXT_WEEK)

    assert (week["status"], week["isCurrent"], week["plannedOn"]) == ("open", True, None)


@pytest.mark.parametrize(
    ("when", "moment", "day"),
    [
        ("fridayEvening", FRIDAY_EVENING, "2026-11-20"),
        ("saturdayMorning", SATURDAY_MORNING, "2026-11-21"),
        ("sundayEvening", SUNDAY_EVENING, "2026-11-22"),
    ],
)
def test_each_setting_opens_next_week_at_its_moment_and_not_a_minute_before(
    plan_client: TestClient, fixed_clock: FixedClock, when: str, moment: datetime, day: str
) -> None:
    choose(plan_client, when)

    fixed_clock.instant = moment - A_MINUTE
    assert read(plan_client, NEXT_WEEK)["status"] == "notOpen"

    fixed_clock.instant = moment
    week = read(plan_client, NEXT_WEEK)
    assert (week["status"], week["isCurrent"], week["plannedOn"]) == ("open", False, day)


def test_set_earlier_after_its_moment_next_week_opens_on_the_next_request(
    plan_client: TestClient, fixed_clock: FixedClock
) -> None:
    fixed_clock.instant = SATURDAY_NOON
    assert read(plan_client, NEXT_WEEK)["status"] == "notOpen"

    choose(plan_client, "fridayEvening")

    assert read(plan_client, NEXT_WEEK)["status"] == "open"


# A target change once next week is open: both weeks follow (decision 1).
LIFTING = {"kind": "count", "sessions": 3, "unit": "lifting sessions"}


def target_sessions(client: TestClient, week: date) -> list[Any]:
    return [task for task in read(client, week)["tasks"] if task["origin"] == "weeklyTarget"]


def set_target(client: TestClient, goal_id: str, target: dict[str, Any]) -> Any:
    response = client.put(f"/api/goals/{goal_id}/weekly-target", json=target)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def lifting_planned(plan_client: TestClient) -> str:
    """A goal with three lifting sessions a week, made before next week was planned."""
    goal: str = create_goal(plan_client, lifting())["id"]
    plan_next_week(plan_client)
    return goal


def test_a_lowered_target_trims_both_weeks(plan_client: TestClient, lifting_planned: str) -> None:
    set_target(plan_client, lifting_planned, LIFTING | {"sessions": 2})

    assert len(target_sessions(plan_client, WEEK)) == 2
    assert len(target_sessions(plan_client, NEXT_WEEK)) == 2


def test_a_raised_target_fills_both_weeks_and_counts_this_one(
    plan_client: TestClient, lifting_planned: str
) -> None:
    answer = set_target(plan_client, lifting_planned, LIFTING | {"sessions": 4})

    assert len(target_sessions(plan_client, WEEK)) == 4
    assert len(target_sessions(plan_client, NEXT_WEEK)) == 4
    assert answer["sessionsThisWeek"] == 4


def test_a_new_unit_renames_both_weeks(plan_client: TestClient, lifting_planned: str) -> None:
    set_target(plan_client, lifting_planned, LIFTING | {"unit": "gym sessions"})

    for week in (WEEK, NEXT_WEEK):
        assert {task["title"] for task in target_sessions(plan_client, week)} == {"Gym session"}


def test_a_target_set_for_next_week_before_this_rule_gives_way(
    plan_client: TestClient, lifting_planned: str, connection: Connection
) -> None:
    connection.execute(
        text(
            "insert into weekly_targets"
            " (id, user_id, goal_id, kind, sessions, unit, effective_from) values"
            " (gen_random_uuid(), :user, :goal, 'count', 5, 'lifting sessions', :week)"
        ),
        {"user": FIXED_USER_ID, "goal": lifting_planned, "week": NEXT_WEEK},
    )

    set_target(plan_client, lifting_planned, LIFTING | {"sessions": 2})

    assert len(target_sessions(plan_client, NEXT_WEEK)) == 2
    later = connection.execute(
        text(
            "select count(*) from weekly_targets"
            " where goal_id = :goal and effective_from > :week and deleted_at is null"
        ),
        {"goal": lifting_planned, "week": WEEK},
    )
    assert later.scalar_one() == 0


# With next week planned on Wednesday, what already acts on both open weeks keeps doing so
# for the rest of the week; nothing placed by hand moves.


def item_days(client: TestClient, week: date) -> list[str | None]:
    return [
        task["plannedDay"]
        for task in read(client, week)["tasks"]
        if task["origin"] == "recurringItem"
    ]


def test_a_goal_made_after_planning_gets_sessions_in_both_weeks(plan_client: TestClient) -> None:
    plan_next_week(plan_client)

    create_goal(plan_client, lifting())

    assert len(target_sessions(plan_client, WEEK)) == 3
    assert len(target_sessions(plan_client, NEXT_WEEK)) == 3


def test_an_item_made_after_planning_has_a_task_in_both_weeks(plan_client: TestClient) -> None:
    plan_next_week(plan_client)

    create(plan_client, weekly("Water the plants", "friday"))

    assert item_days(plan_client, WEEK) == ["2026-11-20"]
    assert item_days(plan_client, NEXT_WEEK) == ["2026-11-27"]


def test_an_item_edited_after_planning_moves_in_both_weeks(plan_client: TestClient) -> None:
    created = create(plan_client, weekly("Water the plants", "thursday"))
    plan_next_week(plan_client)

    edit(plan_client, created, schedule={"kind": "weekly", "weekday": "saturday"})

    assert item_days(plan_client, WEEK) == ["2026-11-21"]
    assert item_days(plan_client, NEXT_WEEK) == ["2026-11-28"]


def test_a_pause_and_a_resume_after_planning_act_on_both_weeks(
    plan_client: TestClient, lifting_planned: str
) -> None:
    assert plan_client.post(f"/api/goals/{lifting_planned}/pause").status_code == 200
    assert (target_sessions(plan_client, WEEK), target_sessions(plan_client, NEXT_WEEK)) == ([], [])

    assert plan_client.post(f"/api/goals/{lifting_planned}/resume").status_code == 200
    assert len(target_sessions(plan_client, WEEK)) == 3
    assert len(target_sessions(plan_client, NEXT_WEEK)) == 3


def test_a_task_placed_by_hand_in_next_week_stays_on_its_day(plan_client: TestClient) -> None:
    plan_next_week(plan_client)
    added = plan_client.put(
        f"/api/tasks/{uuid4()}", json={"title": "Call the dentist", "day": "2026-11-24"}
    ).json()

    create_goal(plan_client, lifting())
    create(
        plan_client,
        item(
            name="Stretch",
            schedule={"kind": "flexible", "times": 6, "period": "week"},
            startsOn=WEDNESDAY,
        ),
    )

    tasks = {task["id"]: task for task in read(plan_client, NEXT_WEEK)["tasks"]}
    assert tasks[added["id"]]["plannedDay"] == "2026-11-24"
