"""A write is refused unless it comes from the app's own origin (ADR-012), or, with local
sign-in on, the phone's local address for it (ADR-014). Browsers send `Origin` on every
write, same-origin included. Reads aren't checked: a page elsewhere can't read the answer,
and the phone may read before it can write."""

from fastapi import HTTPException, Request

from app import config

WRITES = {"POST", "PUT", "PATCH", "DELETE"}


def same_origin(request: Request) -> None:
    if request.method not in WRITES:
        return
    origin = request.headers.get("origin")
    if origin != config.APP_ORIGIN and (
        config.LOCAL_SIGN_IN_ORIGIN is None or origin != config.LOCAL_SIGN_IN_ORIGIN
    ):
        raise HTTPException(status_code=403, detail="Not from the app")
