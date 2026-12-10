"""Test users (spec `e2e-clock`): with `E2E` on, `POST /api/e2e/users` makes a user and a
one-time code at the request's moment; the test signs in through the real local route."""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from app import config
from app.database import Database, get_database
from app.e2e import routes as e2e_routes
from app.main import app

USERS = "/api/e2e/users"
LOCAL = "/api/sign-in/local"
TEST_APP = "http://localhost:5174"
MADE = "2026-12-16T12:00:00-07:00"


@pytest.fixture
def e2e_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "E2E", True)
    monkeypatch.setattr(config, "LOCAL_SIGN_IN_ORIGIN", TEST_APP)


@pytest.fixture
def browser(database: Database) -> Iterator[TestClient]:
    """The test app's browser: signed out, over plain http, on the real clock."""
    app.dependency_overrides[get_database] = lambda: database
    yield TestClient(
        app,
        base_url="http://testserver",
        headers={"Origin": TEST_APP, "X-Time-Zone": "America/Denver"},
    )
    app.dependency_overrides.clear()


def a_name() -> str:
    return f"e2e-{uuid4().hex[:8]}"


def make_user(browser: TestClient, name: str, moment: str = MADE) -> str:
    response = browser.post(USERS, json={"name": name}, headers={"X-E2E-Now": moment})
    assert response.status_code == 201, response.text
    code: str = response.json()["code"]
    return code


def users_named(connection: Connection, name: str) -> int:
    count: int = connection.execute(
        text("select count(*) from users where name = :n"), {"n": name}
    ).scalar_one()
    return count


@pytest.mark.usefixtures("e2e_on")
def test_its_code_signs_in_five_minutes_later(browser: TestClient) -> None:
    code = make_user(browser, a_name())
    later = {"X-E2E-Now": "2026-12-16T12:05:00-07:00"}

    assert browser.post(LOCAL, json={"code": code}, headers=later).status_code == 204
    assert browser.get("/api/settings", headers=later).status_code == 200


@pytest.mark.usefixtures("e2e_on")
def test_its_code_is_spent_after_ten_minutes(browser: TestClient) -> None:
    code = make_user(browser, a_name())
    later = {"X-E2E-Now": "2026-12-16T12:11:00-07:00"}

    assert browser.post(LOCAL, json={"code": code}, headers=later).status_code == 401


@pytest.mark.usefixtures("e2e_on")
def test_a_taken_name_is_a_409(browser: TestClient, connection: Connection) -> None:
    name = a_name()
    make_user(browser, name)

    response = browser.post(USERS, json={"name": name}, headers={"X-E2E-Now": MADE})

    assert response.status_code == 409
    assert users_named(connection, name) == 1


@pytest.mark.usefixtures("e2e_on")
def test_a_name_taken_between_the_check_and_the_write_is_a_409(
    browser: TestClient, connection: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = a_name()
    make_user(browser, name)
    monkeypatch.setattr(e2e_routes, "find_user", lambda database, user: None)

    response = browser.post(USERS, json={"name": name}, headers={"X-E2E-Now": MADE})

    assert response.status_code == 409
    assert users_named(connection, name) == 1


@pytest.mark.usefixtures("e2e_on")
@pytest.mark.parametrize(
    "name", ["", "Upper", "-dash", "a" * 41, str(uuid4()), "bad\x00name", "with space"]
)
def test_a_bad_name_is_a_422(browser: TestClient, name: str) -> None:
    assert browser.post(USERS, json={"name": name}).status_code == 422


def test_off_it_is_a_404_and_no_user_is_made(
    browser: TestClient, connection: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "LOCAL_SIGN_IN_ORIGIN", TEST_APP)
    name = a_name()

    response = browser.post(USERS, json={"name": name})

    assert response.status_code == 404
    assert users_named(connection, name) == 0


@pytest.mark.usefixtures("e2e_on")
def test_a_write_from_another_origin_is_a_403(browser: TestClient, connection: Connection) -> None:
    name = a_name()

    response = browser.post(USERS, json={"name": name}, headers={"Origin": "http://evil.test"})

    assert response.status_code == 403
    assert users_named(connection, name) == 0


def test_it_is_not_in_the_schema() -> None:
    assert not [path for path in app.openapi()["paths"] if "e2e" in path]
