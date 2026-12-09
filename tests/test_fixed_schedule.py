"""A fixed-day task carries its item's schedule, so the task sheet can name the item's days
(spec `fixed-schedule`)."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import FixedClock
from tests.test_goals import ZONE
from tests.test_item_tasks import item_tasks
from tests.test_recurring_items import create, item
from tests.test_task_moves import place
from tests.test_tasks import add_task, one_off

WEEK = date(2026, 11, 16)
NEXT_WEEK = date(2026, 11, 23)
WEDNESDAY = "2026-11-18"
NEXT_WEDNESDAY = datetime(2026, 11, 25, 19, 0, tzinfo=UTC)


@pytest.fixture
def schedule_client(client: TestClient) -> Iterator[TestClient]:
    client.headers["X-Time-Zone"] = ZONE
    yield client


def weekly(*weekdays: str) -> dict[str, Any]:
    return {"kind": "weekly", "weekdays": list(weekdays)}


def monthly(day: int) -> dict[str, Any]:
    return {"kind": "monthly", "dayOfMonth": day}


def schedules(client: TestClient, week: date) -> list[Any]:
    return [task["fixedSchedule"] for task in item_tasks(client, week)]


def test_each_task_of_an_item_on_several_weekdays_carries_all_its_days(
    schedule_client: TestClient,
) -> None:
    create(
        schedule_client,
        item(name="Stretch", schedule=weekly("thursday", "friday"), startsOn=WEDNESDAY),
    )

    assert schedules(schedule_client, WEEK) == [weekly("thursday", "friday")] * 2


@pytest.mark.parametrize("day", [1, 31])
def test_a_monthly_items_task_carries_its_day_of_the_month(
    schedule_client: TestClient, fixed_clock: FixedClock, day: int
) -> None:
    create(schedule_client, item(name="Pay rent", schedule=monthly(day), startsOn=WEDNESDAY))
    fixed_clock.instant = datetime(2026, 11, 30, 19, 0, tzinfo=UTC)

    week = date(2026, 11, 30)
    assert schedules(schedule_client, week) == [monthly(day)]


def test_a_task_put_on_today_because_its_day_had_passed_still_carries_its_day(
    schedule_client: TestClient, fixed_clock: FixedClock
) -> None:
    create(
        schedule_client,
        item(name="Take out the trash", schedule=weekly("monday"), startsOn=WEDNESDAY),
    )
    fixed_clock.instant = NEXT_WEDNESDAY

    [task] = item_tasks(schedule_client, NEXT_WEEK)
    assert task["plannedDay"] == "2026-11-25"
    assert task["fixedSchedule"] == weekly("monday")


def test_a_fixed_day_task_moved_within_its_week_still_carries_its_days(
    schedule_client: TestClient,
) -> None:
    create(
        schedule_client,
        item(name="Water the plants", schedule=weekly("thursday"), startsOn=WEDNESDAY),
    )
    [task] = item_tasks(schedule_client, WEEK)

    moved = place(schedule_client, task["id"], date(2026, 11, 20))

    assert moved.status_code == 200, moved.text
    assert moved.json()["fixedSchedule"] == weekly("thursday")


def test_a_flexible_items_task_carries_none(schedule_client: TestClient) -> None:
    create(
        schedule_client,
        item(name="Stretch", schedule={"kind": "flexible", "times": 1, "period": "week"}),
    )

    assert schedules(schedule_client, WEEK) == [None]


def test_a_task_added_by_hand_carries_none(schedule_client: TestClient) -> None:
    assert add_task(schedule_client)["fixedSchedule"] is None


def test_a_fixed_day_task_that_carried_over_carries_none(
    schedule_client: TestClient, fixed_clock: FixedClock
) -> None:
    create(
        schedule_client,
        item(name="Water the plants", schedule=weekly("thursday"), startsOn=WEDNESDAY),
    )
    fixed_clock.instant = datetime(2026, 11, 23, 19, 0, tzinfo=UTC)

    carried = [task for task in item_tasks(schedule_client, NEXT_WEEK) if task["carriedOver"]]
    assert [task["fixedSchedule"] for task in carried] == [None]


def test_steps_upcoming_and_coming_up_tasks_carry_none(schedule_client: TestClient) -> None:
    goal = one_off(schedule_client)
    add_task(schedule_client, goalId=goal["id"], title="Pack the kitchen")
    add_task(schedule_client, title="Renew the passport", dueDate="2026-12-10")

    steps = schedule_client.get(f"/api/goals/{goal['id']}").json()["steps"]
    upcoming = schedule_client.get("/api/tasks/upcoming").json()["tasks"]
    coming_up = [
        task
        for week in schedule_client.get("/api/coming-up").json()["weeks"]
        for task in week["tasks"]
    ]
    assert [task["fixedSchedule"] for task in steps + upcoming + coming_up] == [None] * 3
