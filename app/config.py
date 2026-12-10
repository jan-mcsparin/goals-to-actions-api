import os
import re
from uuid import UUID

# The only place the product name appears in code, as in the front end's config.ts.
APP_NAME = "Goals to Actions"

# Defaults to the local Postgres in compose.yaml.
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql+psycopg://gta:gta@localhost:5432/gta_dev")

# The founder's account: the one user before sign-in, created by the users migration with
# this id and keeping every row made then. Tests act as this user.
FIXED_USER_ID = UUID("00000000-0000-4000-8000-000000000001")

# The app's own origin: a write from anywhere else is refused (ADR-012). Defaults to the front
# end's dev server; hosted, `https://goals-to-actions.jan-mcsparin.me`.
APP_ORIGIN = os.environ.get("APP_ORIGIN", "http://localhost:5173")

# The name passkeys are bound to (ADR-012). Passkeys work on `localhost` or HTTPS on a real
# name; hosted, `goals-to-actions.jan-mcsparin.me`. A passkey made for one works nowhere else.
PASSKEY_RP_ID = os.environ.get("PASSKEY_RP_ID", "localhost")


def local_sign_in_origin(given: str | None, app_origin: str) -> str | None:
    """Local sign-in by code (ADR-014), for trying the app on a phone over Wi-Fi, where passkeys
    can't work: the address the phone opens, e.g. `http://MacBook-Pro.local:5173`. Unset, it's
    off. It's refused next to an HTTPS app, so it can't be left on where the app is hosted."""
    if not given:
        return None
    if app_origin.startswith("https://"):
        raise ValueError("LOCAL_SIGN_IN_ORIGIN is for local use only: APP_ORIGIN is https")
    if not re.fullmatch(r"http://[^/?#\s]+", given):
        raise ValueError(
            "LOCAL_SIGN_IN_ORIGIN is an http origin, e.g. http://MacBook-Pro.local:5173"
        )
    # Browsers send the host in lower case, whatever case it was typed or named in.
    return given.lower()


LOCAL_SIGN_IN_ORIGIN = local_sign_in_origin(os.environ.get("LOCAL_SIGN_IN_ORIGIN"), APP_ORIGIN)


def e2e(given: str | None, app_origin: str) -> bool:
    """The end-to-end tests' switch (ADR-015): on, a request may name its moment and a test may
    make its own user. On only for `1`; refused next to an HTTPS app, so it can't be left on
    where the app is hosted."""
    if given != "1":
        return False
    if app_origin.startswith("https://"):
        raise ValueError("E2E is for local use only: APP_ORIGIN is https")
    return True


E2E = e2e(os.environ.get("E2E"), APP_ORIGIN)
