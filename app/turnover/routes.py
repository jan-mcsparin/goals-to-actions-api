from fastapi import APIRouter

from app.dependencies import CurrentDatabase, CurrentUserId
from app.schemas import NOT_ALLOWED
from app.tasks.models import Week
from app.tasks.routes import Monday
from app.tasks.week import week_read
from app.turnover import rules
from app.turnover.dependencies import Today

router = APIRouter(tags=["weeks"])


@router.post("/weeks/{week}/wrap-up", responses=NOT_ALLOWED)
def wrap_up_week(
    week: Monday, database: CurrentDatabase, user_id: CurrentUserId, today: Today
) -> Week:
    """Closes the current week early, once next week is open, and returns the new current
    week. Sent again, it returns the current week as it is."""
    with database.transaction(user_id, "wrap up week") as connection:
        current = rules.wrap_up(connection, user_id, week, today)
        return week_read(connection, user_id, current, today)


@router.post("/weeks/{week}/open", responses=NOT_ALLOWED)
def plan_next_week(
    week: Monday, database: CurrentDatabase, user_id: CurrentUserId, today: Today
) -> Week:
    """Opens next week now, on any day of the current week: its recurring work is placed, as
    when the week opens on its own, and this week is untouched. Only next week; sent again,
    it returns the week as it is."""
    with database.transaction(user_id, "plan next week") as connection:
        rules.open_ahead(connection, user_id, week, today)
        return week_read(connection, user_id, week, today)
