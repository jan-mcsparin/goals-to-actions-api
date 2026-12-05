"""The goal's page: the read that `getGoal` and every milestone write return."""

from datetime import date
from uuid import UUID

from sqlalchemy import Connection

from app.db import aspirations, check_ins, goals, milestones, tasks
from app.errors import NotFound
from app.goals.models import Goal, Progress
from app.goals.rules import latest_target, sessions_in
from app.milestones.models import AspirationRef, GoalPage, LatestResult, Milestone
from app.quitting.record import quit_record
from app.tasks import progress
from app.tasks.models import Task


def goal_page(connection: Connection, user_id: UUID, goal_id: UUID, today: date) -> GoalPage:
    goal = goals.Querier(connection).get_goal(id=goal_id, user_id=user_id)
    if goal is None:
        raise NotFound
    rows = list(milestones.Querier(connection).list_milestones(goal_id=goal_id, user_id=user_id))
    results = {
        row.milestone_id: row.result
        for row in check_ins.Querier(connection).milestone_results(goal_id=goal_id, user_id=user_id)
    }
    latest = check_ins.Querier(connection).latest_result(goal_id=goal_id, user_id=user_id)
    hit = sum(row.status == "hit" for row in rows)
    one_off = goal.type == "one_off"
    steps = (
        list(tasks.Querier(connection).list_steps(goal_id=goal_id, user_id=user_id))
        if one_off
        else []
    )
    week = progress.current_week(connection, user_id, today)
    return GoalPage(
        goal=Goal.from_row(goal, latest_target(connection, user_id, goal_id), today),
        aspiration=aspiration_of(connection, user_id, goal.aspiration_id),
        milestones=[
            Milestone.from_row(row, None if row.status == "upcoming" else results.get(row.id))
            for row in rows
        ],
        progress=progress.step_progress(
            (sum(step.state == "done" for step in steps), len(steps)), goal.status
        )
        if one_off
        else Progress.counted(len(rows), hit, goal.status),
        week_progress=progress.goal_week_progress(connection, user_id, goal_id, week),
        sessions_this_week=sessions_in(connection, user_id, goal_id, week),
        steps=[Task.from_row(step) for step in steps],
        latest=None
        if latest is None or latest.result is None
        else LatestResult(result=latest.result, checked_in_on=latest.checked_in_on),
        quit_record=quit_record(connection, user_id, goal, today)
        if goal.type == "quitting"
        else None,
    )


def aspiration_of(
    connection: Connection, user_id: UUID, aspiration_id: UUID | None
) -> AspirationRef | None:
    if aspiration_id is None:
        return None
    row = aspirations.Querier(connection).get_aspiration(id=aspiration_id, user_id=user_id)
    return None if row is None else AspirationRef(id=row.id, name=row.name)
