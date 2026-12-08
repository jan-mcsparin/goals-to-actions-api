"""Goals: the writes that need more than one query. Each runs inside the caller's
transaction."""

from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import Connection

from app.db import (
    aspirations,
    check_ins,
    goals,
    milestones,
    models,
    quit_days,
    recurring_items,
    task_weeks,
    tasks,
    turnover,
    urge_ratings,
    weekly_targets,
)
from app.db.users import GetUserRow
from app.errors import NotAllowed, NotFound
from app.goals.models import TYPE_IN_DATABASE, GoalEdit, NewGoal, WeeklyTargetInput
from app.goals.sessions import session_title
from app.planner import place_new_work
from app.tasks import rules as task_rules
from app.turnover.rules import fill_goal, trim_goal, weeks_in_play
from app.users import lock_user
from app.weeks import OpenWeeks, open_weeks


def weeks_of(owner: GetUserRow, today: date) -> OpenWeeks:
    return open_weeks(today, owner.planned_through_week, owner.closed_through_week)


def create(
    connection: Connection, user_id: UUID, goal_id: UUID, new: NewGoal, today: date
) -> tuple[models.Goal, models.WeeklyTarget | None, int | None]:
    """Adds the goal, and a building goal's first target. Sent again, it returns the goal as
    it is. The last value is how many sessions it has in its target's week."""
    owner = lock_user(connection, user_id)
    week = weeks_of(owner, today).current
    queries = goals.Querier(connection)
    existing = queries.get_goal(id=goal_id, user_id=user_id)
    if existing:
        return (
            existing,
            latest_target(connection, user_id, goal_id),
            sessions_in(connection, user_id, existing, week),
        )
    if new.aspiration_id is not None:
        check_aspiration(connection, user_id, new.aspiration_id)
    start_date = new.start_date or today
    if new.deadline is not None and new.deadline < start_date:
        raise NotAllowed("A deadline can't be before the start date.")
    created = queries.create_goal(
        goals.CreateGoalParams(
            id=goal_id,
            user_id=user_id,
            aspiration_id=new.aspiration_id,
            type=TYPE_IN_DATABASE[new.type],
            label=new.label,
            measurable_line=new.measurable_line,
            baseline=new.baseline,
            start_date=start_date,
            deadline=new.deadline,
        )
    )
    if created is None:
        raise NotAllowed("That id is already in use.")
    target = None
    if new.weekly_target is not None:
        target = set_target(connection, user_id, goal_id, new.weekly_target, week)
        fill_goal(connection, user_id, goal_id, weeks_of(owner, today), today)
    return created, target, sessions_in(connection, user_id, created, week)


def update(
    connection: Connection, user_id: UUID, goal_id: UUID, edit: GoalEdit, today: date
) -> tuple[models.Goal, models.WeeklyTarget | None]:
    """Changes what the person typed. A goal can stay under its retired aspiration, but can't
    be moved under one. An amount target's open sessions follow a new label."""
    owner = lock_user(connection, user_id)
    queries = goals.Querier(connection)
    goal = queries.get_goal(id=goal_id, user_id=user_id)
    if goal is None:
        raise NotFound
    if edit.aspiration_id is not None and edit.aspiration_id != goal.aspiration_id:
        check_aspiration(connection, user_id, edit.aspiration_id)
    if edit.deadline is not None and edit.deadline < goal.start_date:
        raise NotAllowed("A deadline can't be before the start date.")
    if edit.deadline is not None and any(
        row.target_date is not None and row.target_date > edit.deadline
        for row in milestones.Querier(connection).list_milestones(goal_id=goal_id, user_id=user_id)
    ):
        raise NotAllowed("A deadline can't be before a milestone's date.")
    updated = queries.update_goal(
        goals.UpdateGoalParams(
            id=goal_id,
            user_id=user_id,
            label=edit.label,
            measurable_line=edit.measurable_line,
            baseline=edit.baseline,
            aspiration_id=edit.aspiration_id,
            deadline=edit.deadline,
        )
    )
    assert updated is not None
    weeks = weeks_of(owner, today)
    for week in (weeks.current, weeks.next) if weeks.next_open else (weeks.current,):
        new_title = current_title(connection, user_id, updated, week)
        if new_title is not None:
            old_title = current_title(connection, user_id, goal, week)
            rename_sessions(connection, user_id, goal_id, week, old_title, new_title)
    return updated, latest_target(connection, user_id, goal_id)


def set_weekly_target(
    connection: Connection, user_id: UUID, goal_id: UUID, target: WeeklyTargetInput, today: date
) -> tuple[models.Goal, models.WeeklyTarget, int | None]:
    """Sets a building goal's target from this week, and so next week too once it's open
    (spec `plan-next-week`, decision 1). The last value is how many sessions the goal has
    this week afterwards."""
    owner = lock_user(connection, user_id)
    goal = goals.Querier(connection).get_goal(id=goal_id, user_id=user_id)
    if goal is None:
        raise NotFound
    if goal.type != "building":
        raise NotAllowed("Only a building goal has a weekly target.")
    weeks = weeks_of(owner, today)
    in_play = weeks_in_play(weeks)
    old_titles = {week: current_title(connection, user_id, goal, week) for week in in_play}
    # A target set for a later week, as next week's used to be, gives way to this one.
    weekly_targets.Querier(connection).remove_later_weekly_targets(
        goal_id=goal_id, user_id=user_id, effective_from=weeks.current
    )
    set_up = set_target(connection, user_id, goal_id, target, weeks.current)
    new_title = session_title(set_up.kind, set_up.unit, goal.label)
    for week in in_play:
        rename_sessions(connection, user_id, goal_id, week, old_titles[week], new_title)
        if goal.status == "active":
            trim_goal(connection, user_id, goal_id, week, set_up.sessions)
    if goal.status == "active":
        fill_goal(connection, user_id, goal_id, weeks, today)
    return goal, set_up, sessions_in(connection, user_id, goal, weeks.current)


def current_title(
    connection: Connection, user_id: UUID, goal: models.Goal, week: date
) -> str | None:
    """What the target in force that week names the goal's sessions."""
    target = weekly_targets.Querier(connection).goal_weekly_target_for(
        goal_id=goal.id, user_id=user_id, effective_from=week
    )
    return None if target is None else session_title(target.kind, target.unit, goal.label)


def rename_sessions(
    connection: Connection, user_id: UUID, goal_id: UUID, week: date, old: str | None, new: str
) -> None:
    """The week's open sessions still titled what the goal's target named them take the new
    name."""
    if old is not None and new != old:
        tasks.Querier(connection).rename_goal_open_sessions(
            tasks.RenameGoalOpenSessionsParams(
                new_title=new, goal_id=goal_id, user_id=user_id, week=week, old_title=old
            )
        )


@dataclass(frozen=True)
class StatusChange:
    allowed_from: frozenset[str]
    to: str


# What each status change is allowed from, and the status it leaves. Sent again, a change
# whose goal is already in that status returns it unchanged.
PAUSE = StatusChange(frozenset({"active"}), "paused")
RESUME = StatusChange(frozenset({"paused"}), "active")
END = StatusChange(frozenset({"active", "paused"}), "ended")
MARK_REACHED = StatusChange(frozenset({"active", "paused"}), "reached")
REOPEN = StatusChange(frozenset({"reached"}), "active")
GO_AGAIN = StatusChange(frozenset({"ended"}), "active")


def change_status(
    connection: Connection, user_id: UUID, goal_id: UUID, change: StatusChange, today: date
) -> tuple[models.Goal, models.WeeklyTarget | None]:
    """Moves the goal to the change's status. Reached and ended set the end day; coming back
    clears it. Leaving active sets the goal's tasks aside; coming back returns them."""
    owner = lock_user(connection, user_id)
    queries = goals.Querier(connection)
    goal = queries.get_goal(id=goal_id, user_id=user_id)
    if goal is None:
        raise NotFound
    if goal.status != change.to:
        if goal.status not in change.allowed_from:
            raise NotAllowed(f"A goal that is {goal.status} can't be made {change.to}.")
        ended_on = today if change.to in ("reached", "ended") else None
        was = goal.status
        goal = queries.set_goal_status(
            id=goal_id, user_id=user_id, status=change.to, ended_on=ended_on
        )
        assert goal is not None
        current = open_weeks(today, owner.planned_through_week, owner.closed_through_week).current
        if was == "active":
            rows = task_rules.goal_task_weeks(connection, user_id, goal_id)
            task_rules.set_aside(connection, user_id, rows, current)
        elif change.to == "active":
            rows = task_rules.goal_task_weeks(connection, user_id, goal_id)
            back = task_rules.bring_back(
                connection, user_id, rows, current, owner.planned_through_week
            )
            # Placed like a new goal's sessions: from today on, around what's there.
            place_new_work(connection, user_id, back, today)
            fill_goal(connection, user_id, goal_id, weeks_of(owner, today), today)
    return goal, latest_target(connection, user_id, goal_id)


def delete(connection: Connection, user_id: UUID, goal_id: UUID) -> None:
    """A mistake: the goal is hidden everywhere with everything it had. An item continued from
    it stays. Sent again, it changes nothing."""
    lock_user(connection, user_id)
    queries = goals.Querier(connection)
    if queries.get_goal(id=goal_id, user_id=user_id) is None:
        if queries.goal_deleted(id=goal_id, user_id=user_id) is None:
            raise NotFound
        return
    task_weeks.Querier(connection).delete_goal_task_weeks(goal_id=goal_id, user_id=user_id)
    tasks.Querier(connection).delete_goal_tasks(goal_id=goal_id, user_id=user_id)
    check_ins.Querier(connection).delete_goal_check_ins(goal_id=goal_id, user_id=user_id)
    milestones.Querier(connection).delete_goal_milestones(goal_id=goal_id, user_id=user_id)
    weekly_targets.Querier(connection).delete_goal_weekly_targets(goal_id=goal_id, user_id=user_id)
    quit_days.Querier(connection).delete_goal_quit_days(goal_id=goal_id, user_id=user_id)
    urge_ratings.Querier(connection).delete_goal_urge_ratings(goal_id=goal_id, user_id=user_id)
    recurring_items.Querier(connection).clear_from_goal(from_goal_id=goal_id, user_id=user_id)
    queries.delete_goal(id=goal_id, user_id=user_id)


def check_aspiration(connection: Connection, user_id: UUID, aspiration_id: UUID) -> None:
    """A goal goes under one of the owner's active aspirations."""
    aspiration = aspirations.Querier(connection).get_aspiration(id=aspiration_id, user_id=user_id)
    if aspiration is None:
        raise NotFound
    if aspiration.status != "active":
        raise NotAllowed("A goal can't be put under a retired aspiration.")


def sessions_in(connection: Connection, user_id: UUID, goal: models.Goal, week: date) -> int | None:
    """The sessions the goal made in `week`, so how many fit; `None` without a target there,
    or when the goal isn't active (a paused goal's are set aside). A dropped session still
    counts: it fit, and its slot isn't filled again. One deleted is as if never made."""
    if goal.status != "active":
        return None
    target = weekly_targets.Querier(connection).goal_weekly_target_for(
        goal_id=goal.id, user_id=user_id, effective_from=week
    )
    if target is None:
        return None
    found = turnover.Querier(connection).list_goal_sessions_in_week(
        goal_id=goal.id, user_id=user_id, week=week
    )
    return sum(1 for row in found if row.outcome != "set_aside")


def latest_target(
    connection: Connection, user_id: UUID, goal_id: UUID
) -> models.WeeklyTarget | None:
    return weekly_targets.Querier(connection).latest_weekly_target(goal_id=goal_id, user_id=user_id)


def set_target(
    connection: Connection, user_id: UUID, goal_id: UUID, target: WeeklyTargetInput, week: date
) -> models.WeeklyTarget:
    """Sets the goal's target from the week given, replacing one set earlier that week."""
    changed = weekly_targets.Querier(connection).set_weekly_target(
        weekly_targets.SetWeeklyTargetParams(
            id=uuid4(),
            user_id=user_id,
            goal_id=goal_id,
            kind=target.kind,
            sessions=target.sessions,
            amount=target.stored_amount(),
            unit=target.unit,
            effective_from=week,
        )
    )
    latest = changed or latest_target(connection, user_id, goal_id)
    assert latest is not None
    return latest
