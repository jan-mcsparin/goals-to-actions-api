"""Staying signed in (ADR-012): a session row holding the SHA-256 of a random token, and the
token in a `__Host-` cookie no page script can read. A session lasts 90 days from its last use;
last use is written at most once a day, in a small write of its own.

A session started with a code alone on a local network (ADR-014) lasts 14 days, in a cookie
that isn't `Secure`, since the phone reaches the laptop over plain http. It works only while
local sign-in is on."""

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Response
from fastapi.security import APIKeyCookie
from sqlalchemy import Connection

from app import config
from app.database import Database, get_database
from app.db import sessions
from app.db.sessions import StartSessionParams
from app.time_zone import clock

SignedInWith = Literal["passkey", "code"]

# `__Host-`: sent only to this host over HTTPS, never set by a sibling subdomain.
SESSION_COOKIE = "__Host-session"
LOCAL_SESSION_COOKIE = "session"
COOKIE: dict[SignedInWith, str] = {"passkey": SESSION_COOKIE, "code": LOCAL_SESSION_COOKIE}
LIFETIME: dict[SignedInWith, timedelta] = {
    "passkey": timedelta(days=90),
    "code": timedelta(days=14),
}
TOUCH_AFTER = timedelta(days=1)

session_cookie = APIKeyCookie(name=SESSION_COOKIE, scheme_name="session", auto_error=False)
local_session_cookie = APIKeyCookie(
    name=LOCAL_SESSION_COOKIE, scheme_name="localSession", auto_error=False
)


def device_token(
    token: Annotated[str | None, Depends(session_cookie)],
    local_token: Annotated[str | None, Depends(local_session_cookie)],
) -> str | None:
    """This device's session token, from whichever cookie holds it."""
    return token or local_token


DeviceToken = Annotated[str | None, Depends(device_token)]


def hash_token(token: str) -> str:
    """A random 256-bit token needs no salt or slow hash: there's nothing to guess."""
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(
    connection: Connection,
    user_id: UUID,
    moment: datetime,
    signed_in_with: SignedInWith = "passkey",
) -> str:
    """Keeps a new session for this user and returns its token, for the cookie only."""
    token = secrets.token_urlsafe(32)
    sessions.Querier(connection).start_session(
        StartSessionParams(
            id=uuid4(),
            user_id=user_id,
            token_hash=hash_token(token),
            last_used_at=moment,
            signed_in_with=signed_in_with,
        )
    )
    return token


def set_session_cookie(
    response: Response, token: str, signed_in_with: SignedInWith = "passkey"
) -> None:
    response.set_cookie(
        COOKIE[signed_in_with],
        token,
        max_age=int(LIFETIME[signed_in_with].total_seconds()),
        path="/",
        secure=signed_in_with == "passkey",
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response) -> None:
    """With the attributes it was set with, or the browser keeps it."""
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    if config.LOCAL_SIGN_IN_ORIGIN:
        response.delete_cookie(LOCAL_SESSION_COOKIE, path="/", httponly=True, samesite="lax")


def end_session(database: Database, token: str) -> None:
    """Ends the session this token belongs to, if it's still live."""
    with database.read() as connection:
        session = sessions.Querier(connection).find_session(token_hash=hash_token(token))
    if session is None:
        return
    with database.transaction(session.user_id, "sign out") as connection:
        sessions.Querier(connection).end_session(id=session.id, user_id=session.user_id)


def current_user_id(
    response: Response,
    database: Annotated[Database, Depends(get_database)],
    moment: Annotated[datetime, Depends(clock)],
    token: DeviceToken,
) -> UUID:
    """Who is signed in. Without a live session, a 401."""
    if not token:
        raise not_signed_in()
    with database.read() as connection:
        session = sessions.Querier(connection).find_session(token_hash=hash_token(token))
    if session is None:
        raise not_signed_in()
    signed_in_with = signed_in_with_of(session.signed_in_with)
    if moment >= session.last_used_at + LIFETIME[signed_in_with]:
        raise not_signed_in()
    if signed_in_with == "code" and not config.LOCAL_SIGN_IN_ORIGIN:
        raise not_signed_in()
    if moment >= session.last_used_at + TOUCH_AFTER:
        with database.transaction(session.user_id, "use session") as connection:
            sessions.Querier(connection).touch_session(
                id=session.id, user_id=session.user_id, last_used_at=moment
            )
        set_session_cookie(response, token, signed_in_with)
    return session.user_id


def signed_in_with_of(stored: str) -> SignedInWith:
    """The column's check allows only these two."""
    if stored == "passkey":
        return "passkey"
    if stored == "code":
        return "code"
    raise ValueError(f"Unknown sign-in method: {stored}")


def not_signed_in() -> HTTPException:
    return HTTPException(status_code=401, detail="Not signed in")
