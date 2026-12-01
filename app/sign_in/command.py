"""Adding a user, a code to add a passkey, and cutting someone off (ADR-012). Run inside AWS by
someone signed in to the AWS account, which is the root of trust; locally, against the
development database:

    uv run python -m app.sign_in.command add-user <name>
    uv run python -m app.sign_in.command list-users
    uv run python -m app.sign_in.command code <user>
    uv run python -m app.sign_in.command end-sessions <user>      # a lost phone
    uv run python -m app.sign_in.command remove-passkeys <user>   # no longer trusted

A user is named by their name or their id.
"""

import argparse
import re
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.database import Database, database
from app.db import passkeys, sessions, users
from app.sign_in.codes import make_code

# Matches the check on users.name: typed on a command line as is.
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


def add_user(database: Database, name: str, moment: datetime) -> tuple[UUID, str]:
    """A new user at Normal intensity with no weeks opened, and their first code. Their first
    request that needs the day opens their week."""
    user_id = uuid4()
    with database.transaction(user_id, "add user") as connection:
        users.Querier(connection).add_user(id=user_id, name=name)
        return user_id, make_code(connection, user_id, moment)


def is_id(text: str) -> bool:
    try:
        UUID(text)
    except ValueError:
        return False
    return True


def find_user(database: Database, user: str) -> UUID | None:
    """The user named by `user`, an id or a name."""
    with database.read() as connection:
        querier = users.Querier(connection)
        try:
            user_id = UUID(user)
        except ValueError:
            row = querier.get_user_by_name(name=user)
            return row.id if row is not None else None
        return user_id if querier.get_user(id=user_id) is not None else None


def list_users(database: Database) -> list[users.ListUsersRow]:
    with database.read() as connection:
        return list(users.Querier(connection).list_users())


def code_for(database: Database, user_id: UUID, moment: datetime) -> str:
    """A new code for an existing user."""
    with database.transaction(user_id, "make sign-in code") as connection:
        return make_code(connection, user_id, moment)


def end_sessions(database: Database, user_id: UUID) -> int:
    """Signs the user out on every device. Returns how many sessions ended."""
    with database.transaction(user_id, "end sessions") as connection:
        return sessions.Querier(connection).end_user_sessions(user_id=user_id)


def remove_passkeys(database: Database, user_id: UUID) -> tuple[int, int]:
    """Cuts the user off: removes every passkey and signs them out on every device, so only a
    new code lets them back in. Returns how many passkeys were removed and sessions ended."""
    with database.transaction(user_id, "remove passkeys") as connection:
        removed = passkeys.Querier(connection).remove_user_passkeys(user_id=user_id)
        ended = sessions.Querier(connection).end_user_sessions(user_id=user_id)
    return removed, ended


def main(
    argv: list[str] | None = None,
    database: Database = database,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.sign_in.command")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("add-user", help="add a user and print their first code").add_argument(
        "name", help="lowercase letters, digits and dashes"
    )
    commands.add_parser("list-users", help="print each user's name and id")
    for command, summary in (
        ("code", "print a new code for a user"),
        ("end-sessions", "sign a user out on every device"),
        ("remove-passkeys", "remove every passkey of a user, and sign them out everywhere"),
    ):
        commands.add_parser(command, help=summary).add_argument("user", help="a name or an id")
    arguments = parser.parse_args(argv)

    if arguments.command == "add-user":
        name = arguments.name
        if not NAME.fullmatch(name):
            print(f"A name is lowercase letters, digits and dashes: {name}", file=sys.stderr)
            return 1
        if is_id(name):
            print(f"A name can't look like an id: {name}", file=sys.stderr)
            return 1
        if find_user(database, name) is not None:
            print(f"That name is taken: {name}", file=sys.stderr)
            return 1
        new_user_id, code = add_user(database, name, now())
        print(f"Added user {new_user_id} ({name})")
        print(f"Code: {code} (works once, for ten minutes)")
        return 0

    if arguments.command == "list-users":
        for row in list_users(database):
            print(f"{row.name or '-'}  {row.id}  added {row.created_at:%Y-%m-%d}")
        return 0

    user_id = find_user(database, arguments.user)
    if user_id is None:
        print(f"No such user: {arguments.user}", file=sys.stderr)
        return 1
    if arguments.command == "code":
        print(f"Code: {code_for(database, user_id, now())} (works once, for ten minutes)")
    elif arguments.command == "end-sessions":
        print(f"Sessions ended: {end_sessions(database, user_id)}")
    else:
        removed, ended = remove_passkeys(database, user_id)
        print(f"Passkeys removed: {removed}")
        print(f"Sessions ended: {ended}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
