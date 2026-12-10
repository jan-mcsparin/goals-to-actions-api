"""The test moment (spec `e2e-clock`): with `E2E` on, a request names its moment in `X-E2E-Now`.
These tests use the real `clock`, not the conftest's pinned one."""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app import config
from app.config import APP_ORIGIN, FIXED_USER_ID
from app.database import Database, get_database
from app.main import app
from app.sign_in.session import SESSION_COOKIE, start_session

ZONE = "America/Denver"
# Wednesday 16 Dec 2026, noon in Denver; that week starts Monday the 14th.
WEDNESDAY = "2026-12-16T12:00:00-07:00"
# Sunday 13 Dec 2026, 6:30 p.m. in Denver, the evening before that week.
SUNDAY_EVENING = "2026-12-13T18:30:00-07:00"

ClientAt = Callable[[datetime], TestClient]


@pytest.fixture
def client_at(database: Database) -> Iterator[ClientAt]:
    """A client on the real clock, signed in by a session started at `start`."""

    def make(start: datetime) -> TestClient:
        with database.transaction(FIXED_USER_ID, "start session") as connection:
            token = start_session(connection, FIXED_USER_ID, start)
        return TestClient(
            app,
            base_url="https://testserver",
            cookies={SESSION_COOKIE: token},
            headers={"Origin": APP_ORIGIN, "X-Time-Zone": ZONE},
        )

    app.dependency_overrides[get_database] = lambda: database
    yield make
    app.dependency_overrides.clear()


@pytest.fixture
def e2e_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "E2E", True)


def read(client: TestClient, week: str, moment: str | None) -> dict[str, object]:
    headers = {"X-E2E-Now": moment} if moment is not None else {}
    response = client.get(f"/api/weeks/{week}", headers=headers)
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


@pytest.mark.usefixtures("e2e_on")
def test_on_the_header_sets_today(client_at: ClientAt) -> None:
    client = client_at(datetime.fromisoformat(WEDNESDAY))

    assert read(client, "2026-12-14", WEDNESDAY)["isCurrent"] is True
    assert read(client, "2026-12-07", WEDNESDAY)["isCurrent"] is False


@pytest.mark.usefixtures("e2e_on", "sunday_opening")
def test_on_a_sunday_evening_opens_next_week(client_at: ClientAt) -> None:
    client = client_at(datetime.fromisoformat(SUNDAY_EVENING))

    week = read(client, "2026-12-07", SUNDAY_EVENING)

    assert week["isCurrent"] is True
    assert week["nextWeekOpen"] is True


@pytest.mark.usefixtures("e2e_on")
def test_on_without_the_header_it_is_the_real_moment(client_at: ClientAt) -> None:
    client = client_at(datetime.now(UTC))
    today = datetime.now(ZoneInfo(ZONE)).date()
    monday = today - timedelta(days=today.weekday())

    assert read(client, monday.isoformat(), None)["isCurrent"] is True


@pytest.mark.usefixtures("e2e_on")
@pytest.mark.parametrize("given", ["tomorrow", "2026-12-16T12:00:00", "", "2026-13-01T00:00Z"])
def test_on_a_header_that_is_not_a_moment_with_an_offset_is_a_422(
    client_at: ClientAt, given: str
) -> None:
    client = client_at(datetime.now(UTC))

    response = client.get("/api/weeks/2026-12-14", headers={"X-E2E-Now": given})

    assert response.status_code == 422
    [error] = response.json()["detail"]
    assert error["loc"] == ["header", "x-e2e-now"]


@pytest.mark.parametrize("given", ["2031-01-08T12:00:00-07:00", "tomorrow"])
def test_off_the_header_changes_nothing(client_at: ClientAt, given: str) -> None:
    client = client_at(datetime.now(UTC))

    assert read(client, "2031-01-06", given)["isCurrent"] is False
