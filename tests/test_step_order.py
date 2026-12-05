"""A one-off goal's steps keep a hand order (spec `task-edit` 4)."""

from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection

from tests.test_aspirations import add_other_user
from tests.test_check_off import check_off
from tests.test_goals import ZONE, create_goal, lifting
from tests.test_tasks import add_task, one_off


@pytest.fixture
def steps_client(client: TestClient) -> Iterator[TestClient]:
    client.headers["X-Time-Zone"] = ZONE
    yield client


def add_steps(client: TestClient, goal_id: str, *titles: str) -> list[str]:
    return [add_task(client, title=title, goalId=goal_id)["id"] for title in titles]


def listed(client: TestClient, goal_id: str) -> list[str]:
    return [step["title"] for step in client.get(f"/api/goals/{goal_id}").json()["steps"]]


def reorder(client: TestClient, goal_id: str, ids: list[str]) -> Any:
    return client.post(f"/api/goals/{goal_id}/steps/reorder", json={"ids": ids})


def test_new_steps_go_last(steps_client: TestClient) -> None:
    goal = one_off(steps_client)

    add_steps(steps_client, goal["id"], "Book the movers", "Pack the kitchen", "Hand in keys")

    assert listed(steps_client, goal["id"]) == [
        "Book the movers",
        "Pack the kitchen",
        "Hand in keys",
    ]


def test_a_reorder_puts_the_steps_in_the_order_given(steps_client: TestClient) -> None:
    goal = one_off(steps_client)
    book, pack, keys = add_steps(steps_client, goal["id"], "Book", "Pack", "Keys")
    check_off(steps_client, pack)

    response = reorder(steps_client, goal["id"], [keys, book, pack])
    again = reorder(steps_client, goal["id"], [keys, book, pack])

    assert response.status_code == 200, response.text
    assert [step["title"] for step in response.json()["steps"]] == ["Keys", "Book", "Pack"]
    assert again.json() == response.json()
    assert listed(steps_client, goal["id"]) == ["Keys", "Book", "Pack"]


def test_a_dropped_step_leaves_the_order(steps_client: TestClient) -> None:
    goal = one_off(steps_client)
    book, pack, keys = add_steps(steps_client, goal["id"], "Book", "Pack", "Keys")
    steps_client.post(f"/api/tasks/{pack}/drop")

    assert reorder(steps_client, goal["id"], [keys, book]).status_code == 200
    add_steps(steps_client, goal["id"], "Clean")

    assert listed(steps_client, goal["id"]) == ["Keys", "Book", "Clean"]


@pytest.mark.parametrize("which", ["missing", "extra", "twice"])
def test_a_list_that_isnt_every_step_once_is_refused(steps_client: TestClient, which: str) -> None:
    goal = one_off(steps_client)
    book, pack = add_steps(steps_client, goal["id"], "Book", "Pack")
    ids = {"missing": [book], "extra": [book, pack, str(uuid4())], "twice": [book, pack, book]}

    assert reorder(steps_client, goal["id"], ids[which]).status_code == 409
    assert listed(steps_client, goal["id"]) == ["Book", "Pack"]


def test_another_users_goal_is_not_found(steps_client: TestClient, connection: Connection) -> None:
    add_other_user(connection)

    assert reorder(steps_client, str(uuid4()), []).status_code == 404


def test_a_goal_that_isnt_one_off_has_no_step_order(steps_client: TestClient) -> None:
    goal = create_goal(steps_client, lifting())

    assert reorder(steps_client, goal["id"], []).status_code == 409
