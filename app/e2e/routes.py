"""For the end-to-end tests only (ADR-015, spec `e2e-clock`): a test makes its own user and a
one-time code, at the moment its request names, then signs in through the local route like a
phone. Off unless `E2E` is on, and left out of the schema: it's no part of the contract."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import AfterValidator, Field
from sqlalchemy.exc import IntegrityError

from app import config
from app.dependencies import CurrentDatabase
from app.errors import NotAllowed, NotFound
from app.schemas import ApiModel, NoNul
from app.sign_in.command import NAME, add_user, find_user, is_id
from app.time_zone import clock


def e2e_on() -> None:
    """Off, every route here is a 404, before its body is read."""
    if not config.E2E:
        raise NotFound


NAME_TAKEN = "That name is taken"

router = APIRouter(prefix="/e2e", dependencies=[Depends(e2e_on)], include_in_schema=False)


def not_an_id(name: str) -> str:
    if is_id(name):
        raise ValueError("A name can't look like an id.")
    return name


class NewUser(ApiModel):
    """`add-user`'s rule for a name."""

    name: Annotated[str, Field(pattern=NAME.pattern), NoNul, AfterValidator(not_an_id)]


class NewCode(ApiModel):
    code: str


@router.post("/users", status_code=201)
def add_test_user(
    body: NewUser, database: CurrentDatabase, moment: Annotated[datetime, Depends(clock)]
) -> NewCode:
    """A new user and their first code, made at the request's moment. Two requests for one
    name at once both pass the first check; the unique name decides, and the loser is a 409."""
    if find_user(database, body.name) is not None:
        raise NotAllowed(NAME_TAKEN)
    try:
        _, code = add_user(database, body.name, moment)
    except IntegrityError:
        raise NotAllowed(NAME_TAKEN) from None
    return NewCode(code=code)
