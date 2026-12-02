"""Local sign-in by code (ADR-014): for trying the app on a phone over Wi-Fi, where passkeys
can't work. Off unless `LOCAL_SIGN_IN_ORIGIN` is set, and refused next to an HTTPS app. A code
alone starts a session that lasts 14 days, in a cookie that isn't `Secure`."""

from collections.abc import Iterator
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from app import config
from app.config import local_sign_in_origin
from app.database import Database
from app.sign_in.command import add_user
from app.sign_in.session import LOCAL_SESSION_COOKIE, SESSION_COOKIE
from tests.conftest import PINNED, FixedClock

LOCAL = "/api/sign-in/local"
# As the browser sends it: the Mac's name, lower-cased.
PHONE = "http://macbook-pro.local:5173"
DAY = timedelta(days=1)


@pytest.fixture
def tester(database: Database) -> tuple[UUID, str]:
    """An invited tester and their first code, as the command makes them."""
    return add_user(database, uuid4().hex[:8], PINNED)


@pytest.fixture
def local_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "LOCAL_SIGN_IN_ORIGIN", PHONE)


@pytest.fixture
def phone(client: TestClient, local_on: None) -> Iterator[TestClient]:
    """Signed out, over plain http, from the phone's address for the app."""
    client.cookies.clear()
    client.base_url = client.base_url.copy_with(scheme="http")
    client.headers["Origin"] = PHONE
    yield client


def aspiration_names(client: TestClient) -> list[str]:
    return [a["name"] for a in client.get("/api/aspirations").json()["aspirations"]]


# The switch


def test_unset_it_is_off() -> None:
    assert local_sign_in_origin(None, "http://localhost:5173") is None
    assert local_sign_in_origin("", "http://localhost:5173") is None


def test_it_takes_the_phones_http_address() -> None:
    assert local_sign_in_origin(PHONE, "http://localhost:5173") == PHONE


def test_it_is_read_in_lower_case_as_browsers_send_it() -> None:
    named = "http://MacBook-Pro.local:5173"

    assert local_sign_in_origin(named, "http://localhost:5173") == PHONE


def test_the_api_wont_start_with_it_next_to_an_https_app() -> None:
    with pytest.raises(ValueError, match="local use only"):
        local_sign_in_origin(PHONE, "https://goals-to-actions.jan-mcsparin.me")


@pytest.mark.parametrize(
    "given",
    ["https://phone.local:5173", "MacBook-Pro.local", PHONE + "/", PHONE + "/app", "http://"],
)
def test_it_must_be_an_http_origin(given: str) -> None:
    with pytest.raises(ValueError, match="http origin"):
        local_sign_in_origin(given, "http://localhost:5173")


def test_off_the_route_is_a_404_and_the_code_is_kept(
    client: TestClient, tester: tuple[UUID, str], connection: Connection
) -> None:
    client.cookies.clear()

    response = client.post(LOCAL, json={"code": tester[1]})

    assert response.status_code == 404
    assert "set-cookie" not in response.headers
    used = connection.execute(
        text("select used_at from sign_in_codes where user_id = :u"), {"u": tester[0]}
    ).scalar_one()
    assert used is None


def test_off_a_write_from_the_phone_is_refused(client: TestClient) -> None:
    response = client.put(
        f"/api/aspirations/{uuid4()}", json={"name": "Be fit"}, headers={"Origin": PHONE}
    )

    assert response.status_code == 403


# Signing in


def test_a_good_code_signs_the_phone_in(phone: TestClient, tester: tuple[UUID, str]) -> None:
    response = phone.post(LOCAL, json={"code": tester[1]})

    assert response.status_code == 204
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{LOCAL_SESSION_COOKIE}=")
    for flag in ("HttpOnly", "Max-Age=1209600", "Path=/", "SameSite=lax"):
        assert flag in cookie
    assert "Secure" not in cookie
    assert SESSION_COOKIE not in cookie
    assert phone.get("/api/aspirations").status_code == 200


def test_the_session_is_the_codes_user(
    phone: TestClient, tester: tuple[UUID, str], connection: Connection
) -> None:
    phone.post(LOCAL, json={"code": tester[1]})

    row = connection.execute(
        text("select signed_in_with from sessions where user_id = :u"), {"u": tester[0]}
    ).one()
    assert row.signed_in_with == "code"


def test_a_write_from_the_phone_lands(phone: TestClient, tester: tuple[UUID, str]) -> None:
    phone.post(LOCAL, json={"code": tester[1]})

    response = phone.put(f"/api/aspirations/{uuid4()}", json={"name": "Be fit"})

    assert response.status_code == 200
    assert aspiration_names(phone) == ["Be fit"]


def test_a_code_works_once(phone: TestClient, tester: tuple[UUID, str]) -> None:
    phone.post(LOCAL, json={"code": tester[1]})
    phone.cookies.clear()

    response = phone.post(LOCAL, json={"code": tester[1]})

    assert response.status_code == 401
    assert "set-cookie" not in response.headers


def test_a_wrong_code_is_refused(phone: TestClient) -> None:
    response = phone.post(LOCAL, json={"code": "AAAA-AAAA-AAAA-AAAA-AAAA"})

    assert response.status_code == 401


def test_a_code_past_ten_minutes_is_refused(
    phone: TestClient, tester: tuple[UUID, str], fixed_clock: FixedClock
) -> None:
    fixed_clock.instant = PINNED + timedelta(minutes=10)

    assert phone.post(LOCAL, json={"code": tester[1]}).status_code == 401


def test_the_audit_names_the_action(
    phone: TestClient, tester: tuple[UUID, str], connection: Connection
) -> None:
    phone.post(LOCAL, json={"code": tester[1]})

    actions = connection.execute(
        text("select table_name, action from audit_log where user_id = :u order by id"),
        {"u": tester[0]},
    ).all()
    assert ("sign_in_codes", "sign in with code") in [tuple(row) for row in actions]


# How long it lasts


def test_it_lasts_14_days_from_last_use(
    phone: TestClient, tester: tuple[UUID, str], fixed_clock: FixedClock
) -> None:
    phone.post(LOCAL, json={"code": tester[1]})

    fixed_clock.instant = PINNED + 14 * DAY - timedelta(minutes=1)
    response = phone.get("/api/aspirations")
    assert response.status_code == 200
    assert response.headers["set-cookie"].startswith(f"{LOCAL_SESSION_COOKIE}=")

    fixed_clock.instant = fixed_clock.instant + 14 * DAY - timedelta(minutes=1)
    assert phone.get("/api/aspirations").status_code == 200


def test_unused_for_14_days_it_ends(
    phone: TestClient, tester: tuple[UUID, str], fixed_clock: FixedClock
) -> None:
    phone.post(LOCAL, json={"code": tester[1]})
    fixed_clock.instant = PINNED + 14 * DAY

    assert phone.get("/api/aspirations").status_code == 401


def test_a_passkey_session_still_lasts_90_days(
    client: TestClient, local_on: None, fixed_clock: FixedClock
) -> None:
    fixed_clock.instant = PINNED + 14 * DAY

    assert client.get("/api/aspirations").status_code == 200


def test_turned_off_its_sessions_stop_working(
    phone: TestClient, tester: tuple[UUID, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    phone.post(LOCAL, json={"code": tester[1]})
    monkeypatch.setattr(config, "LOCAL_SIGN_IN_ORIGIN", None)

    assert phone.get("/api/aspirations").status_code == 401


def test_signing_out_ends_it_and_clears_its_cookie(
    phone: TestClient, tester: tuple[UUID, str]
) -> None:
    phone.post(LOCAL, json={"code": tester[1]})
    token = phone.cookies[LOCAL_SESSION_COOKIE]

    response = phone.post("/api/sign-in/sign-out")

    cleared = response.headers.get_list("set-cookie")
    assert any(cookie.startswith(f'{LOCAL_SESSION_COOKIE}="";') for cookie in cleared)
    phone.cookies.set(LOCAL_SESSION_COOKIE, token)
    assert phone.get("/api/aspirations").status_code == 401
