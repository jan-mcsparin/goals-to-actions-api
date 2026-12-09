from fastapi import APIRouter

from app.dependencies import CurrentDatabase, CurrentUserId
from app.planner import Move as PlannedMove
from app.schemas import NOT_ALLOWED
from app.tasks.models import Move, Replanned, ReplanRequest, UndoReplanRequest, Week
from app.tasks.routes import Monday
from app.tasks.week import week_read
from app.turnover import replan, rules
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


@router.post("/weeks/{week}/replan", responses=NOT_ALLOWED)
def replan_week(
    week: Monday,
    request: ReplanRequest,
    database: CurrentDatabase,
    user_id: CurrentUserId,
    today: Today,
) -> Replanned:
    """Places the app's own open recurring work again, with the rule a week's opening uses:
    the current week from tomorrow (or today, if asked), or next week once it's planned.
    Only goal sessions and flexible recurring tasks move, in the bank or on a day still
    ahead; nothing placed by hand, done or on a fixed day. Returns the week and what moved.
    Sent again, nothing more moves, and the answer says so."""
    with database.transaction(user_id, "re-plan week") as connection:
        moves = replan.replan_week(
            connection, user_id, week, today, include_today=request.include_today
        )
        return Replanned(
            week=week_read(connection, user_id, week, today),
            moves=[Move(task_id=m.task_id, from_day=m.from_day, to_day=m.to_day) for m in moves],
        )


@router.post("/weeks/{week}/replan/undo")
def undo_replan(
    week: Monday,
    request: UndoReplanRequest,
    database: CurrentDatabase,
    user_id: CurrentUserId,
    today: Today,
) -> Week:
    """Puts back what `replanWeek` moved: send its `moves` as they came. A task moved, done
    or placed by hand since stays where it is, and nothing goes on a day before today.
    Sent again, nothing more changes."""
    with database.transaction(user_id, "undo re-plan") as connection:
        moves = [PlannedMove(m.task_id, m.from_day, m.to_day) for m in request.moves]
        replan.undo_replan(connection, user_id, week, today, moves)
        return week_read(connection, user_id, week, today)
