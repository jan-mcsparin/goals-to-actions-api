from fastapi import APIRouter

from app.db import users
from app.dependencies import CurrentDatabase, CurrentUserId
from app.settings import rules
from app.settings.models import (
    INTENSITY_IN_DATABASE,
    PLAN_NEXT_WEEK_IN_DATABASE,
    IntensityChoice,
    PlanNextWeekChoice,
    Settings,
)

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("")
def get_settings(database: CurrentDatabase, user_id: CurrentUserId) -> Settings:
    with database.read() as connection:
        owner = users.Querier(connection).get_user(id=user_id)
    assert owner is not None
    return Settings.from_stored(owner.intensity, owner.plan_next_week)


@router.put("/intensity")
def set_intensity(
    body: IntensityChoice, database: CurrentDatabase, user_id: CurrentUserId
) -> Settings:
    with database.transaction(user_id, "set intensity") as connection:
        stored = rules.set_intensity(connection, user_id, INTENSITY_IN_DATABASE[body.intensity])
    return Settings.from_stored(stored.intensity, stored.plan_next_week)


@router.put("/plan-next-week")
def set_plan_next_week(
    body: PlanNextWeekChoice, database: CurrentDatabase, user_id: CurrentUserId
) -> Settings:
    """When next week opens on its own if the person hasn't planned it. A moment already
    past this week opens it on the next request."""
    with database.transaction(user_id, "set plan next week") as connection:
        stored = rules.set_plan_next_week(
            connection, user_id, PLAN_NEXT_WEEK_IN_DATABASE[body.plan_next_week]
        )
    return Settings.from_stored(stored.intensity, stored.plan_next_week)
