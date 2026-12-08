from uuid import UUID

from sqlalchemy import Connection

from app.db import users
from app.db.users import GetUserRow, SetIntensityRow, SetPlanNextWeekRow


def set_intensity(
    connection: Connection, user_id: UUID, intensity: str
) -> GetUserRow | SetIntensityRow:
    """Saves the intensity, writing only when it changes, so a repeat leaves no trace."""
    queries = users.Querier(connection)
    owner = queries.get_user(id=user_id)
    assert owner is not None
    if owner.intensity == intensity:
        return owner
    saved = queries.set_intensity(id=user_id, intensity=intensity)
    assert saved is not None
    return saved


def set_plan_next_week(
    connection: Connection, user_id: UUID, when: str
) -> GetUserRow | SetPlanNextWeekRow:
    """Saves when next week opens on its own, writing only when it changes. Its moment counts
    from the next request (spec `plan-next-week`, decision 4)."""
    queries = users.Querier(connection)
    owner = queries.get_user(id=user_id)
    assert owner is not None
    if owner.plan_next_week == when:
        return owner
    saved = queries.set_plan_next_week(id=user_id, plan_next_week=when)
    assert saved is not None
    return saved
