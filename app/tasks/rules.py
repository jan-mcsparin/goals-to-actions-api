"""Tasks: the writes. Each runs inside the caller's transaction. A task's state and its rows
change together; the database checks they agree at commit."""

from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import Connection

from app.db import goals, models, recurring_items, task_weeks, tasks
from app.db.models import TaskWeek
from app.db.task_weeks import ListGoalTaskWeeksRow, ListItemTaskWeeksRow
from app.db.turnover import ListRowsToCloseRow
from app.errors import NotAllowed, NotFound
from app.tasks.models import (
    CheckOff,
    NewTask,
    Placing,
    ScheduleIt,
    StepOrder,
    StillMattersAnswer,
    Swap,
    TaskEdit,
    ToBank,
    is_fixed_day,
)
from app.turnover.endings import ending_for
from app.users import lock_user
from app.weeks import OpenWeeks, open_weeks, week_done_in, week_of

# A row of a goal's or an item's open tasks, with the task's origin.
WorkRow = ListGoalTaskWeeksRow | ListItemTaskWeeksRow
Row = TaskWeek | WorkRow | ListRowsToCloseRow


@dataclass(frozen=True)
class Landing:
    """Where a new task goes: a week's bank (no day), or a day in it."""

    week: date
    day: date | None = None


def add(connection: Connection, user_id: UUID, task_id: UUID, new: NewTask, today: date) -> None:
    """Adds a task by hand. Never refused over where it goes: under a goal that isn't active
    (paused on another device while this was queued) it's set aside, and comes back with the
    goal. Sent again, it changes nothing."""
    owner = lock_user(connection, user_id)
    queries = tasks.Querier(connection)
    if queries.get_task(id=task_id, user_id=user_id):
        return
    goal_type, goal_active = None, True
    if new.goal_id is not None:
        goal = goals.Querier(connection).get_goal(id=new.goal_id, user_id=user_id)
        if goal is None:
            raise NotFound
        goal_type, goal_active = goal.type, goal.status == "active"
    added = queries.add_task(
        tasks.AddTaskParams(
            id=task_id,
            user_id=user_id,
            title=new.title,
            goal_id=new.goal_id,
            due_date=new.due_date,
            time_kind=None if new.time_of_day is None else new.time_of_day.kind,
            time_of_day=None if new.time_of_day is None else new.time_of_day.stored(),
        )
    )
    if added is None:
        raise NotAllowed("That id is already in use.")
    if goal_type == "one_off":
        queries.put_step_last(id=task_id, goal_id=new.goal_id, user_id=user_id)
    goes = landing(
        new,
        goal_type,
        today,
        open_weeks(today, owner.planned_through_week, owner.closed_through_week),
    )
    if goes is not None:
        add_row(
            connection,
            user_id,
            task_id,
            goes.week,
            day=goes.day,
            placed_by_hand=True,
            outcome=None if goal_active else "set_aside",
        )


def landing(new: NewTask, goal_type: str | None, today: date, weeks: OpenWeeks) -> Landing | None:
    """Where a task added by hand goes. None: it waits with no row, on the upcoming list or
    as a one-off goal's step."""
    if new.day is not None:
        if day_allowed(new.day, today):
            return Landing(weeks.week_for(new.day), new.day)
        return Landing(weeks.current)
    if new.due_date is not None:
        due_week = week_of(new.due_date)
        if due_week <= weeks.current:
            return Landing(weeks.current)
        return Landing(due_week) if due_week in weeks else None
    return None if goal_type == "one_off" else Landing(weeks.current)


def day_allowed(day: date, today: date) -> bool:
    """A task can go on a day from today on, in the current week or a later one, opened or
    not (spec `on-a-day`). When today is before the current week (after a wrap-up, or a
    flight west), today and the rest of its week belong to the current week
    (`OpenWeeks.week_for`)."""
    return day >= today


def add_row(
    connection: Connection,
    user_id: UUID,
    task_id: UUID,
    week: date,
    *,
    day: date | None = None,
    placed_by_hand: bool = False,
    outcome: str | None = None,
) -> None:
    task_weeks.Querier(connection).add_task_week(
        task_weeks.AddTaskWeekParams(
            id=uuid4(),
            user_id=user_id,
            task_id=task_id,
            week=week,
            planned_day=day,
            placed_by_hand=placed_by_hand and day is not None,
            outcome=outcome,
        )
    )


def update(connection: Connection, user_id: UUID, task_id: UUID, edit: TaskEdit) -> None:
    """Changes what was typed. Only an open task: a rename queued while offline mustn't change
    a task that has since been done, dropped or lapsed. Sent again, it changes nothing. Takes
    the lock, so a check-off arriving at once can't land between the check and the write."""
    lock_user(connection, user_id)
    task = get(connection, user_id, task_id)
    if task.state != "open":
        raise NotAllowed(f"A {task.state} task can't be edited.")
    updated = tasks.Querier(connection).update_task(
        tasks.UpdateTaskParams(
            id=task_id,
            user_id=user_id,
            title=edit.title,
            due_date=edit.due_date,
            time_kind=None if edit.time_of_day is None else edit.time_of_day.kind,
            time_of_day=None if edit.time_of_day is None else edit.time_of_day.stored(),
        )
    )
    if updated is None:
        raise NotFound


def check_off(
    connection: Connection, user_id: UUID, task_id: UUID, done: CheckOff, today: date
) -> None:
    """Marks the task and its row in play done. A task with no row in play (a one-off goal's
    waiting step, from the goal's page) gets a done row on the day the phone sent. A check-off
    that arrives after its week closed still counts: a lapsed task's last row turns to done,
    and one that rolled over is done on its row in the new week. Sent again, it changes
    nothing more."""
    owner = lock_user(connection, user_id)
    task = get(connection, user_id, task_id)
    if task.state == "dropped":
        raise NotAllowed("A dropped task can't be checked off.")
    rows = list(task_weeks.Querier(connection).list_task_weeks(task_id=task_id, user_id=user_id))
    if task.state == "lapsed":
        # Done in a week that has since closed, sent late: the lapse wasn't final.
        set_outcome(connection, user_id, rows[-1], "done")
    elif task.state == "open":
        row = in_play(rows)
        weeks = open_weeks(today, owner.planned_through_week, owner.closed_through_week)
        if row is not None and row.week > weeks.current:
            raise NotAllowed("Next week's tasks can't be checked off until it starts.")
        if row is None:
            week = week_done_in(done.completed_on, weeks.current, owner.wrapped_up_on)
            mark_done_without_a_row_in_play(
                connection, user_id, task_id, rows, done.completed_on, week
            )
        else:
            set_outcome(connection, user_id, row, "done")
    tasks.Querier(connection).set_task_done(
        tasks.SetTaskDoneParams(
            id=task_id,
            user_id=user_id,
            completed_at=done.completed_at,
            completed_on=done.completed_on,
            value_logged=done.stored_value(),
        )
    )


def mark_done_without_a_row_in_play(
    connection: Connection,
    user_id: UUID,
    task_id: UUID,
    rows: list[TaskWeek],
    day: date,
    week: date,
) -> None:
    """A waiting step checked off from the goal's page gets a done row on that day, in the
    day's week (`week_done_in`). A set-aside task whose latest row is in a later week
    is done on that row, so a done task's last row is always done."""
    if rows and rows[-1].week > week:
        set_outcome(connection, user_id, rows[-1], "done")
        return
    existing = next((row for row in rows if row.week == week), None)
    if existing is None:
        add_row(connection, user_id, task_id, week, day=day, outcome="done")
    else:
        set_row(connection, user_id, existing, day=day, placed_by_hand=False, outcome="done")


def uncheck(connection: Connection, user_id: UUID, task_id: UUID, today: date) -> None:
    """Puts a done task's row back as it was, on its day or in its bank, or set aside there
    if its goal isn't active or its item is off. If that row's week has closed, the task gets
    the ending the week would have given it: rolled over into the current week's bank, or
    lapsed. Sent again, it changes nothing more."""
    owner = lock_user(connection, user_id)
    task = get(connection, user_id, task_id)
    if task.state == "open":
        return
    if task.state != "done":
        raise NotAllowed(f"A {task.state} task can't be unchecked.")
    rows = list(task_weeks.Querier(connection).list_task_weeks(task_id=task_id, user_id=user_id))
    done_row = rows[-1]
    current = open_weeks(today, owner.planned_through_week, owner.closed_through_week).current
    queries = tasks.Querier(connection)
    queries.set_task_open(id=task_id, user_id=user_id)
    in_play = None if work_is_active(connection, user_id, task) else "set_aside"
    if done_row.week >= current:
        set_outcome(connection, user_id, done_row, in_play)
    elif ending_for(connection, user_id, task, done_row.week) == "rolls_over":
        set_outcome(connection, user_id, done_row, "rolled_over")
        add_row(connection, user_id, task_id, current, outcome=in_play)
    else:
        set_outcome(connection, user_id, done_row, "lapsed")
        queries.set_task_closed(id=task_id, user_id=user_id, state="lapsed")


def work_is_active(connection: Connection, user_id: UUID, task: models.Task) -> bool:
    """Whether the task's goal is active, or its recurring item on. A task with neither is
    always in play."""
    if task.goal_id is not None:
        goal = goals.Querier(connection).get_goal(id=task.goal_id, user_id=user_id)
        return goal is not None and goal.status == "active"
    if task.recurring_item_id is not None:
        item = recurring_items.Querier(connection).get_recurring_item(
            id=task.recurring_item_id, user_id=user_id
        )
        return item is not None and item.active
    return True


def get(connection: Connection, user_id: UUID, task_id: UUID) -> models.Task:
    task = tasks.Querier(connection).get_task(id=task_id, user_id=user_id)
    if task is None:
        raise NotFound
    return task


def in_play(rows: list[TaskWeek]) -> TaskWeek | None:
    return next((row for row in rows if row.outcome is None), None)


def set_outcome(connection: Connection, user_id: UUID, row: Row, outcome: str | None) -> None:
    """Closes a row, or puts it back in play, on the day it had."""
    set_row(
        connection,
        user_id,
        row,
        day=row.planned_day,
        placed_by_hand=row.placed_by_hand,
        outcome=outcome,
    )


def set_row(
    connection: Connection,
    user_id: UUID,
    row: Row,
    *,
    day: date | None,
    placed_by_hand: bool,
    outcome: str | None,
) -> None:
    task_weeks.Querier(connection).set_task_week(
        task_weeks.SetTaskWeekParams(
            id=row.id,
            user_id=user_id,
            planned_day=day,
            placed_by_hand=placed_by_hand and day is not None,
            outcome=outcome,
        )
    )


def place(
    connection: Connection, user_id: UUID, task_id: UUID, placing: Placing, today: date
) -> None:
    """Puts the task on a day, placed by hand: pulling it from the bank, or moving it to
    another day. A task added by hand can go to a day in another week; a generated one stays
    in its own. A fixed-day task can move too, within its week: placed by hand, it stays where
    it was put when its item changes (web-frontend #82). A waiting task, with no row in play,
    gets one on the day (spec `place-waiting`)."""
    owner = lock_user(connection, user_id)
    rows = list(task_weeks.Querier(connection).list_task_weeks(task_id=task_id, user_id=user_id))
    playing = in_play(rows)
    if already_there(playing, placing.day):
        return
    weeks = open_weeks(today, owner.planned_through_week, owner.closed_through_week)
    if playing is None:
        place_waiting(connection, user_id, task_id, rows, placing.day, today, weeks)
        return
    row = row_in_week(connection, user_id, task_id, placing.week)
    if weeks.week_for(placing.day) == row.week:
        check_day(placing.day, row.week, today, weeks)
        set_row(connection, user_id, row, day=placing.day, placed_by_hand=True, outcome=None)
    else:
        move_to_week(connection, user_id, task_id, row, placing.day, today, weeks)


def place_waiting(
    connection: Connection,
    user_id: UUID,
    task_id: UUID,
    rows: list[TaskWeek],
    day: date,
    today: date,
    weeks: OpenWeeks,
) -> None:
    """An open task added by hand with no row in play, such as a one-off goal's undated step,
    gets a row on the day, placed by hand. Under a goal that isn't active, the row is set
    aside, as `add` does."""
    task = get(connection, user_id, task_id)
    if task.state != "open" or task.origin != "by_hand":
        raise NotAllowed("The task isn't in play.")
    if not day_allowed(day, today):
        raise NotAllowed("A task goes on a day from today on.")
    week = weeks.week_for(day)
    if any(row.week == week for row in rows):
        raise NotAllowed("The task already has a row in that week.")
    active = work_is_active(connection, user_id, task)
    add_row(
        connection,
        user_id,
        task_id,
        week,
        day=day,
        placed_by_hand=True,
        outcome=None if active else "set_aside",
    )


def already_there(row: TaskWeek | None, day: date) -> bool:
    """A move sent again: its row in play has left the week it was sent from, for the day it
    named."""
    return row is not None and row.planned_day == day and row.placed_by_hand


def move_to_week(
    connection: Connection,
    user_id: UUID,
    task_id: UUID,
    row: TaskWeek,
    day: date,
    today: date,
    weeks: OpenWeeks,
) -> None:
    """The row in play moves to the day's week: a change of mind, not an ending, so nothing
    rolls over (spec `on-a-day`, decisions 1, 3 and 4)."""
    if get(connection, user_id, task_id).origin != "by_hand":
        raise NotAllowed("A goal session or a recurring task stays in its own week.")
    if not day_allowed(day, today):
        raise NotAllowed("A task goes on a day from today on.")
    week = weeks.week_for(day)
    rows = task_weeks.Querier(connection).list_task_weeks(task_id=task_id, user_id=user_id)
    if any(other.week == week for other in rows):
        raise NotAllowed("The task already has a row in that week.")
    task_weeks.Querier(connection).move_task_week(
        id=row.id, user_id=user_id, week=week, planned_day=day
    )


def move_to_bank(
    connection: Connection, user_id: UUID, task_id: UUID, to_bank: ToBank, today: date
) -> None:
    """Clears the task's day. Nothing else changes. A waiting task added by hand, with no row
    in play (such as a one-off goal's step), gets one in the current week's bank, as
    `place_waiting` gives one a day (spec `task-edit` 3)."""
    owner = lock_user(connection, user_id)
    rows = list(task_weeks.Querier(connection).list_task_weeks(task_id=task_id, user_id=user_id))
    if in_play(rows) is None:
        weeks = open_weeks(today, owner.planned_through_week, owner.closed_through_week)
        bank_waiting(connection, user_id, task_id, rows, weeks.current)
        return
    row = row_in_week(connection, user_id, task_id, to_bank.week)
    keep_on_its_day(connection, user_id, task_id, row, None)
    to_the_bank(connection, user_id, row)


def bank_waiting(
    connection: Connection, user_id: UUID, task_id: UUID, rows: list[TaskWeek], week: date
) -> None:
    """An open task added by hand with no row in play goes in the week's bank, set aside under
    a goal that isn't active, as `place_waiting` puts one on a day. Sent again, the set-aside
    row it made answers for it."""
    task = get(connection, user_id, task_id)
    if task.state != "open" or task.origin != "by_hand":
        raise NotAllowed("The task isn't in play.")
    latest = rows[-1] if rows else None
    if latest and (latest.week, latest.planned_day, latest.outcome) == (week, None, "set_aside"):
        return
    if any(row.week == week for row in rows):
        raise NotAllowed("The task already has a row in that week.")
    active = work_is_active(connection, user_id, task)
    add_row(connection, user_id, task_id, week, outcome=None if active else "set_aside")


def to_the_bank(connection: Connection, user_id: UUID, row: Row) -> None:
    """In play, with no day."""
    set_row(connection, user_id, row, day=None, placed_by_hand=False, outcome=None)


def row_in_week(connection: Connection, user_id: UUID, task_id: UUID, week: date) -> TaskWeek:
    """The task's row in play, which must be in the week the change was made in."""
    get(connection, user_id, task_id)
    rows = list(task_weeks.Querier(connection).list_task_weeks(task_id=task_id, user_id=user_id))
    row = in_play(rows)
    if row is None:
        raise NotAllowed("The task isn't in play.")
    if row.week != week:
        raise NotAllowed("The task has moved on to another week.")
    return row


def keep_on_its_day(
    connection: Connection, user_id: UUID, task_id: UUID, row: TaskWeek, day: date | None
) -> None:
    """A fixed-day task never goes to the bank in the week it was due, so it can't be moved there
    or swapped out. One with no day yet can be placed."""
    if row.planned_day is None or day == row.planned_day:
        return
    view = tasks.Querier(connection).get_task_view(id=task_id, user_id=user_id)
    if view is not None and is_fixed_day(view.item_kind, view.carried_over):
        raise NotAllowed("This one stays on its day.")


def check_day(day: date, week: date, today: date, weeks: OpenWeeks) -> None:
    if weeks.week_for(day) != week or not day_allowed(day, today):
        raise NotAllowed("A task goes on a day from today on, in its own week.")


def swap(connection: Connection, user_id: UUID, task_id: UUID, swap: Swap, today: date) -> None:
    """Trades a task on a day for one from the bank. Both are checked before either
    changes. The bank can be another week's: a task added by hand in this week's bank can take
    a day in next week, as `place` moves it, and the day's task goes to next week's bank (spec
    `task-edit` 2)."""
    owner = lock_user(connection, user_id)
    if swap.bank_task_id == task_id:
        raise NotAllowed("A task can't be swapped with itself.")
    bank_week = swap.bank_week or swap.week
    across = bank_week != swap.week
    if across and already_swapped(connection, user_id, task_id, swap):
        return
    weeks = open_weeks(today, owner.planned_through_week, owner.closed_through_week)
    to_bank = row_in_week(connection, user_id, task_id, swap.week)
    keep_on_its_day(connection, user_id, task_id, to_bank, None)
    placed = row_in_week(connection, user_id, swap.bank_task_id, bank_week)
    check_day(swap.day, swap.week, today, weeks)
    if across:
        check_swap_across(connection, user_id, swap, weeks)
    to_the_bank(connection, user_id, to_bank)
    if across:
        task_weeks.Querier(connection).move_task_week(
            id=placed.id, user_id=user_id, week=swap.week, planned_day=swap.day
        )
    else:
        set_row(connection, user_id, placed, day=swap.day, placed_by_hand=True, outcome=None)


def already_swapped(connection: Connection, user_id: UUID, task_id: UUID, swap: Swap) -> bool:
    """A swap across weeks sent again: the bank task's row has left the bank's week for the
    day, and the day's task is in its week's bank."""
    queries = task_weeks.Querier(connection)
    placed = in_play(list(queries.list_task_weeks(task_id=swap.bank_task_id, user_id=user_id)))
    banked = in_play(list(queries.list_task_weeks(task_id=task_id, user_id=user_id)))
    return (
        placed is not None
        and banked is not None
        and (placed.week, placed.planned_day, placed.placed_by_hand) == (swap.week, swap.day, True)
        and (banked.week, banked.planned_day) == (swap.week, None)
    )


def check_swap_across(connection: Connection, user_id: UUID, swap: Swap, weeks: OpenWeeks) -> None:
    """Only into an open week (it has a bank), and only a task added by hand moves weeks."""
    if swap.week not in weeks:
        raise NotAllowed("That week hasn't opened.")
    if get(connection, user_id, swap.bank_task_id).origin != "by_hand":
        raise NotAllowed("A goal session or a recurring task stays in its own week.")
    rows = task_weeks.Querier(connection).list_task_weeks(
        task_id=swap.bank_task_id, user_id=user_id
    )
    if any(row.week == swap.week for row in rows):
        raise NotAllowed("The task already has a row in that week.")


def later(connection: Connection, user_id: UUID, task_id: UUID) -> None:
    """A one-off goal's step leaves its week and waits on the goal again: its row in play is
    deleted, so the week never had it. Under a goal that isn't active, so are its set-aside
    rows, or resuming the goal would bring it back: a step's set-aside row stays in the week it
    was set aside in, even once that week closes (`close_weeks`), so it's the step's state, not
    history. Other tasks are always in some week, or done. Sent again, it changes nothing."""
    lock_user(connection, user_id)
    task = get(connection, user_id, task_id)
    if task.state != "open":
        raise NotAllowed(f"A {task.state} step can't wait.")
    if not is_step(connection, user_id, task):
        raise NotAllowed("Only a one-off goal's step can wait with no week.")
    rows = list(task_weeks.Querier(connection).list_task_weeks(task_id=task_id, user_id=user_id))
    for row in rows:
        if row.outcome in (None, "set_aside"):
            task_weeks.Querier(connection).delete_task_week(id=row.id, user_id=user_id)


def is_step(connection: Connection, user_id: UUID, task: models.Task) -> bool:
    """A task added by hand under a one-off goal."""
    if task.origin != "by_hand" or task.goal_id is None:
        return False
    goal = goals.Querier(connection).get_goal(id=task.goal_id, user_id=user_id)
    return goal is not None and goal.type == "one_off"


def drop(connection: Connection, user_id: UUID, task_id: UUID) -> None:
    """ "I decided not to do this." The task stays in history, and its row in play closes.
    Sent again, it changes nothing more."""
    lock_user(connection, user_id)
    task = get(connection, user_id, task_id)
    if task.state == "dropped":
        return
    if task.state != "open":
        raise NotAllowed(f"A {task.state} task can't be dropped.")
    rows = list(task_weeks.Querier(connection).list_task_weeks(task_id=task_id, user_id=user_id))
    row = in_play(rows)
    if row is not None:
        set_outcome(connection, user_id, row, "dropped")
    tasks.Querier(connection).set_task_closed(id=task_id, user_id=user_id, state="dropped")


def delete(connection: Connection, user_id: UUID, task_id: UUID) -> None:
    """A mistake: the task and its week records are hidden everywhere. Sent again, it changes
    nothing."""
    lock_user(connection, user_id)
    queries = tasks.Querier(connection)
    if queries.get_task(id=task_id, user_id=user_id) is None:
        if queries.task_deleted(id=task_id, user_id=user_id) is None:
            raise NotFound
        return
    hide(connection, user_id, task_id)


def hide(connection: Connection, user_id: UUID, task_id: UUID) -> None:
    """Deletes the task and its week records."""
    task_weeks.Querier(connection).delete_task_weeks(task_id=task_id, user_id=user_id)
    tasks.Querier(connection).delete_task(id=task_id, user_id=user_id)


def answer_still_matters(
    connection: Connection, user_id: UUID, task_id: UUID, answer: StillMattersAnswer, today: date
) -> None:
    """ "Still matter?": keep it, put it on a day, or drop it. Keep and schedule start the
    count of rollovers again. Each answer sent again changes nothing more."""
    lock_user(connection, user_id)
    task = get(connection, user_id, task_id)
    if answer.answer == "drop":
        drop(connection, user_id, task_id)
        return
    if task.state != "open":
        raise NotAllowed(f"A {task.state} task can't be asked.")
    if isinstance(answer, ScheduleIt):
        place(connection, user_id, task_id, Placing(week=answer.week, day=answer.day), today)
    tasks.Querier(connection).set_still_matters_answered(
        id=task_id, user_id=user_id, still_matters_answered_on=today
    )


def goal_task_weeks(connection: Connection, user_id: UUID, goal_id: UUID) -> list[WorkRow]:
    return list(
        task_weeks.Querier(connection).list_goal_task_weeks(goal_id=goal_id, user_id=user_id)
    )


def item_task_weeks(connection: Connection, user_id: UUID, item_id: UUID) -> list[WorkRow]:
    return list(
        task_weeks.Querier(connection).list_item_task_weeks(
            recurring_item_id=item_id, user_id=user_id
        )
    )


def set_aside(connection: Connection, user_id: UUID, rows: list[WorkRow], current: date) -> None:
    """A goal leaving active, or a recurring item turned off: its unfinished tasks' rows in
    every open week are set aside. They keep their day, but no day shows them."""
    for row in rows:
        if row.outcome is None and row.week >= current:
            set_outcome(connection, user_id, row, "set_aside")


def bring_back(
    connection: Connection,
    user_id: UUID,
    rows: list[WorkRow],
    current: date,
    planned_through_week: date | None,
) -> list[UUID]:
    """A goal resumed, reopened or gone again, or an item turned on. A set-aside task in a
    week that hasn't opened returns to its day, placed by hand (spec `on-a-day`, decision 2);
    one whose week is open returns to that week's bank; one added by hand whose week has
    closed gets a row in the current week's bank. Last week's generated tasks don't come
    back. Returns the tasks put in an open week's bank, for the caller to hand the planner:
    recurring work brought back is placed like new work (`place_new_work`, which leaves the
    rest in the bank)."""
    banked: list[UUID] = []
    latest = {row.task_id: row for row in rows}  # oldest week first, so the last one wins
    for row in latest.values():
        if row.outcome != "set_aside":
            continue
        if planned_through_week is None or row.week > planned_through_week:
            set_outcome(connection, user_id, row, None)
        elif row.week >= current:
            to_the_bank(connection, user_id, row)
            banked.append(row.task_id)
        elif row.origin == "by_hand":
            add_row(connection, user_id, row.task_id, current)
    return banked


def reorder_steps(connection: Connection, user_id: UUID, goal_id: UUID, order: StepOrder) -> None:
    """Puts a one-off goal's listed steps in the order given, which must name each once."""
    lock_user(connection, user_id)
    goal = goals.Querier(connection).get_goal(id=goal_id, user_id=user_id)
    if goal is None:
        raise NotFound
    if goal.type != "one_off":
        raise NotAllowed("Only a one-off goal's steps have an order.")
    queries = tasks.Querier(connection)
    listed = [row.id for row in queries.list_steps(goal_id=goal_id, user_id=user_id)]
    if len(order.ids) != len(listed) or set(order.ids) != set(listed):
        raise NotAllowed("The order must list every step of the goal once.")
    if order.ids == listed:
        return
    queries.clear_step_positions(ids=order.ids, goal_id=goal_id, user_id=user_id)
    queries.set_step_positions(ids=order.ids, goal_id=goal_id, user_id=user_id)
