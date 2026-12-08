"""A recurring item's tasks in the open weeks: made when it's created or turned on (spec
`week-turnover`). What an edit does is in `test_item_edits.py`."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import FixedClock
from tests.test_goals import ZONE
from tests.test_recurring_items import create, item, turn

WEEK = date(2026, 11, 16)
NEXT_WEEK = date(2026, 11, 23)
WEDNESDAY = "2026-11-18"
SATURDAY = datetime(2026, 11, 21, 17, 0, tzinfo=UTC)
SUNDAY_EVENING = datetime(2026, 11, 23, 2, 0, tzinfo=UTC)


@pytest.fixture
def items_client(client: TestClient) -> Iterator[TestClient]:
    client.headers["X-Time-Zone"] = ZONE
    yield client


def weekly(name: str, weekday: str) -> dict[str, Any]:
    return item(name=name, schedule={"kind": "weekly", "weekdays": [weekday]}, startsOn=WEDNESDAY)


def item_tasks(client: TestClient, week: date) -> list[Any]:
    tasks = client.get(f"/api/weeks/{week}").json()["tasks"]
    return [task for task in tasks if task["origin"] == "recurringItem"]


def test_a_weekly_item_for_thursday_created_on_wednesday_has_this_weeks_task(
    items_client: TestClient,
) -> None:
    create(items_client, weekly("Water the plants", "thursday"))

    assert [task["title"] for task in item_tasks(items_client, WEEK)] == ["Water the plants"]


def test_a_weekly_item_for_tuesday_created_on_wednesday_waits_for_next_week(
    items_client: TestClient,
) -> None:
    create(items_client, weekly("Take out the trash", "tuesday"))

    assert item_tasks(items_client, WEEK) == []


def test_a_flexible_item_created_on_saturday_has_two_of_its_three(
    items_client: TestClient, fixed_clock: FixedClock
) -> None:
    fixed_clock.instant = SATURDAY

    create(
        items_client,
        item(
            name="Stretch",
            schedule={"kind": "flexible", "times": 3, "period": "week"},
            startsOn="2026-11-21",
        ),
    )

    assert len(item_tasks(items_client, WEEK)) == 2


def test_turned_off_and_on_in_the_same_week_it_gets_its_old_tasks_back(
    items_client: TestClient,
) -> None:
    created = create(items_client, weekly("Water the plants", "thursday"))
    before = [task["id"] for task in item_tasks(items_client, WEEK)]

    turn(items_client, created["id"], "off")
    assert item_tasks(items_client, WEEK) == []
    turn(items_client, created["id"], "on")

    assert [task["id"] for task in item_tasks(items_client, WEEK)] == before


def test_turned_on_in_a_later_week_it_gets_that_weeks_tasks(
    items_client: TestClient, fixed_clock: FixedClock
) -> None:
    created = create(items_client, weekly("Water the plants", "thursday"))
    turn(items_client, created["id"], "off")

    fixed_clock.instant = datetime(2026, 11, 25, 19, 0, tzinfo=UTC)
    turn(items_client, created["id"], "on")

    assert [task["title"] for task in item_tasks(items_client, NEXT_WEEK)] == ["Water the plants"]


def days_of(client: TestClient, week: date) -> list[Any]:
    return [task["plannedDay"] for task in item_tasks(client, week)]


def test_a_weekly_item_for_today_goes_on_today(items_client: TestClient) -> None:
    create(items_client, weekly("Water the plants", "wednesday"))

    assert days_of(items_client, WEEK) == [WEDNESDAY]


def test_a_weekly_item_for_a_later_day_goes_on_its_day(items_client: TestClient) -> None:
    create(items_client, weekly("Water the plants", "friday"))

    assert days_of(items_client, WEEK) == ["2026-11-20"]


def test_an_item_on_several_weekdays_has_a_task_on_each_day(
    items_client: TestClient, fixed_clock: FixedClock
) -> None:
    body = item(
        name="Stretch",
        schedule={"kind": "weekly", "weekdays": ["monday", "thursday", "friday"]},
        startsOn=WEDNESDAY,
    )
    item_id = create(items_client, body)["id"]

    # Monday was before it started.
    assert days_of(items_client, WEEK) == ["2026-11-19", "2026-11-20"]
    create(items_client, body, item_id)
    assert days_of(items_client, WEEK) == ["2026-11-19", "2026-11-20"]

    fixed_clock.instant = datetime(2026, 11, 23, 19, 0, tzinfo=UTC)
    # Last week's undone Thursday and Friday roll over into the bank.
    assert days_of(items_client, NEXT_WEEK) == [
        "2026-11-23",
        "2026-11-26",
        "2026-11-27",
        None,
        None,
    ]


def test_an_item_on_the_31st_goes_on_the_last_day_of_a_shorter_month(
    items_client: TestClient, fixed_clock: FixedClock
) -> None:
    body = item(
        name="Pay the card", schedule={"kind": "monthly", "dayOfMonth": 31}, startsOn=WEDNESDAY
    )
    create(items_client, body)

    fixed_clock.instant = datetime(2026, 11, 30, 19, 0, tzinfo=UTC)
    assert days_of(items_client, date(2026, 11, 30)) == ["2026-11-30"]


def test_a_monthly_item_for_today_goes_on_today(items_client: TestClient) -> None:
    create(
        items_client,
        item(
            name="Check the smoke alarm",
            schedule={"kind": "monthly", "dayOfMonth": 18},
            startsOn=WEDNESDAY,
        ),
    )

    assert days_of(items_client, WEEK) == [WEDNESDAY]


def test_an_item_for_today_sent_twice_changes_nothing_more(items_client: TestClient) -> None:
    body = weekly("Water the plants", "wednesday")
    item_id = create(items_client, body)["id"]
    before = item_tasks(items_client, WEEK)

    create(items_client, body, item_id)

    assert item_tasks(items_client, WEEK) == before


def test_an_item_for_today_turned_on_in_a_later_week_goes_on_today(
    items_client: TestClient, fixed_clock: FixedClock
) -> None:
    created = create(items_client, weekly("Water the plants", "wednesday"))
    turn(items_client, created["id"], "off")
    fixed_clock.instant = datetime(2026, 11, 25, 19, 0, tzinfo=UTC)

    turn(items_client, created["id"], "on")

    assert days_of(items_client, NEXT_WEEK) == ["2026-11-25"]
