"""planNextWeek: the person opens next week on any day of the current week (spec
`plan-next-week`). The clock is pinned to Wednesday 18 Nov 2026."""

from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from tests.test_goals import ZONE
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
