"""Opening a week: what fills its bank (spec `week-turnover`). Runs inside the caller's
transaction, and takes the moment as an argument: nothing here reads the clock."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import Connection

from app.database import set_audit_action
from app.db import goals, models, planner, recurring_items, tasks, turnover, users, weekly_targets
from app.db.users import GetUserRow
from app.errors import NotAllowed
from app.goals.sessions import session_title
from app.planner import place_new_work
from app.tasks.rules import add_row, hide, set_outcome
from app.turnover.due import (
    ItemSchedule,
    Slot,
    fixed_day,
    goal_slots,
    item_slots,
    next_week_opens_at,
    period_start,
)
from app.turnover.endings import ending_of, schedule_of
from app.turnover.rework import REMOVED_FROM, WeekTask, rework
from app.users import lock_user
from app.weeks import OpenWeeks, current_week, open_weeks


@dataclass(frozen=True)
class Due:
    """What the weeks are due, from the user's two markers and the moment."""

    close: bool
    open_current: bool
    open_next: bool

    def __bool__(self) -> bool:
        return self.close or self.open_current or self.open_next


def what_is_due(owner: GetUserRow, now: datetime) -> Due:
    current = current_week(now.date(), owner.closed_through_week)
    planned = owner.planned_through_week
    opens_at = next_week_opens_at(owner.plan_next_week, current, now.tzinfo)
    closed = owner.closed_through_week
    return Due(
        close=closed is None or closed < current - timedelta(weeks=1),
        open_current=planned is None or planned < current,
        open_next=opens_at is not None
        and now >= opens_at
        and (planned is None or planned <= current),
    )


def catch_up(connection: Connection, user_id: UUID, now: datetime) -> bool:
    """Brings the weeks up to date: opens the current week if it isn't open, and next week
    from the moment the person's setting names. Returns whether it did anything. Safe to run
    twice."""
    owner = lock_user(connection, user_id)
    due = what_is_due(owner, now)
    if not due:
        return False
    current = current_week(now.date(), owner.closed_through_week)
    if due.close:
        last = current - timedelta(weeks=1)
        close_weeks(connection, user_id, last, current, owner.closed_through_week)
        mark_closed(connection, user_id, last)
    set_audit_action(connection, "open week")
    if due.open_current:
        open_week(connection, user_id, current, now.date())
    if due.open_next:
        open_week(connection, user_id, current + timedelta(weeks=1), now.date())
        users.Querier(connection).set_next_week_opened_on(
            id=user_id, next_week_opened_on=now.date()
        )
    return True


NEVER = date(1, 1, 1)


def mark_closed(connection: Connection, user_id: UUID, week: date) -> None:
    owner = users.Querier(connection).get_user(id=user_id)
    assert owner is not None
    if owner.closed_through_week is None or owner.closed_through_week < week:
        users.Querier(connection).set_closed_through_week(id=user_id, closed_through_week=week)


def close_weeks(
    connection: Connection, user_id: UUID, through: date, carry_to: date, after: date | None
) -> None:
    """Closes every week up to `through` that hasn't been closed, oldest first. Each unfinished
    row gets its ending: it rolls over into `carry_to`'s bank, or lapses and closes its task.
    A week with no rows has nothing to close. A set-aside generated task ends with its week or
    period and its row keeps saying set aside; one added by hand waits."""
    queries = turnover.Querier(connection)
    for row in queries.list_rows_to_close(user_id=user_id, through=through, after=after or NEVER):
        ends = ending_of(row.origin, row.item_kind, row.item_period, row.period_start, row.week)
        if row.outcome is None:
            if ends == "rolls_over":
                set_outcome(connection, user_id, row, "rolled_over")
                add_row(connection, user_id, row.task_id, carry_to)
            else:
                set_outcome(connection, user_id, row, "lapsed")
                tasks.Querier(connection).set_task_closed(
                    id=row.task_id, user_id=user_id, state="lapsed"
                )
        elif row.origin == "by_hand":
            continue
        else:
            if ends == "rolls_over" and row.item_kind == "flexible":
                add_row(connection, user_id, row.task_id, carry_to, outcome="set_aside")
            else:
                tasks.Querier(connection).set_task_closed(
                    id=row.task_id, user_id=user_id, state="lapsed"
                )


def wrap_up(connection: Connection, user_id: UUID, week: date, today: date) -> date:
    """The person closes the current week early, once next week is open: the same close as
    Monday's, and next week becomes the current one. Returns the current week afterwards.
    Sent again, the week is already closed and nothing changes."""
    owner = lock_user(connection, user_id)
    weeks = open_weeks(today, owner.planned_through_week, owner.closed_through_week)
    if week < weeks.current:
        return weeks.current
    if week > weeks.current:
        raise NotAllowed("Only the current week can be wrapped up.")
    if not weeks.next_open:
        raise NotAllowed("A week can be wrapped up once next week is open.")
    close_weeks(connection, user_id, week, weeks.next, owner.closed_through_week)
    mark_closed(connection, user_id, week)
    # The rest of the closed week now belongs to the new current week (spec `plan-next-week`).
    users.Querier(connection).set_wrapped_up_on(id=user_id, wrapped_up_on=today)
    return weeks.next


def open_ahead(connection: Connection, user_id: UUID, week: date, today: date) -> None:
    """The person plans next week now, on any day of the current week (spec `plan-next-week`):
    the same opening as the setting's, and the day is kept for the week read. Sent again, the
    week is already open and nothing changes."""
    owner = lock_user(connection, user_id)
    weeks = open_weeks(today, owner.planned_through_week, owner.closed_through_week)
    if week != weeks.next:
        raise NotAllowed("Only next week can be planned ahead.")
    if weeks.next_open:
        return
    open_week(connection, user_id, week, today)
    users.Querier(connection).set_next_week_opened_on(id=user_id, next_week_opened_on=today)


def open_week(connection: Connection, user_id: UUID, week: date, today: date) -> list[UUID]:
    """Fills a week's bank: the sessions of each active goal's target, the recurring tasks due
    in it, and open tasks now due. Makes only what's missing, then hands the new tasks to the
    planner and marks the week opened."""
    made: list[UUID] = []
    existing = existing_slots(connection, user_id, week)
    for goal, target in active_goals(connection, user_id, week):
        made += make_sessions(connection, user_id, goal, target, week, today, existing)
    for item in recurring_items.Querier(connection).list_recurring_items(user_id=user_id):
        if item.active:
            made += make_item_tasks(connection, user_id, item, week, today, existing)
    for due in turnover.Querier(connection).list_due_tasks_without_rows(
        user_id=user_id, due_date=week + timedelta(days=6)
    ):
        add_row(connection, user_id, due, week)
    mark_opened(connection, user_id, week)
    # Opening places from today on: Sunday evening's first placement may use the whole week.
    place_new_work(connection, user_id, made, max(today, week))
    return made


def make_sessions(
    connection: Connection,
    user_id: UUID,
    goal: models.Goal,
    target: models.WeeklyTarget,
    week: date,
    today: date,
    existing: set[tuple[UUID | None, UUID | None, date, int]],
) -> list[UUID]:
    """The goal's sessions for the week that aren't there yet, named by the target."""
    title = session_title(target.kind, target.unit, goal.label)
    return [
        add_generated(connection, user_id, week, title, goal.id, None, slot)
        for slot in goal_slots(target.sessions, week, max(goal.start_date, today))
        if (goal.id, None, *slot) not in existing
    ]


def make_item_tasks(
    connection: Connection,
    user_id: UUID,
    item: models.RecurringItem,
    week: date,
    today: date,
    existing: set[tuple[UUID | None, UUID | None, date, int]],
) -> list[UUID]:
    """The item's tasks for the period `week` is in that aren't there yet."""
    return [
        add_generated(connection, user_id, week, item.name, None, item.id, slot)
        for slot in item_slots(schedule_of(item), week, max(item.starts_on, today))
        if (None, item.id, *slot) not in existing
    ]


def fill_item(
    connection: Connection, user_id: UUID, item_id: UUID, weeks: OpenWeeks, today: date
) -> None:
    """An item created or turned on: each open week gets the tasks it's missing."""
    item = recurring_items.Querier(connection).get_recurring_item(id=item_id, user_id=user_id)
    if item is None or not item.active:
        return
    made: list[UUID] = []
    for week in weeks_in_play(weeks):
        existing = existing_slots(connection, user_id, week)
        new = make_item_tasks(connection, user_id, item, week, today, existing)
        made += new
    # The person just asked for this work, so it may go on today (#70).
    if made:
        place_new_work(connection, user_id, made, today)


def rework_item(
    connection: Connection,
    user_id: UUID,
    item: models.RecurringItem,
    before: ItemSchedule,
    weeks: OpenWeeks,
    today: date,
    *,
    make: bool,
) -> None:
    """An item whose schedule changed (spec `recurring-edit`): in each open week its own tasks
    take the new schedule's slots, a fixed-day task moves to its new day from today on, extra
    open ones the app placed are removed, and, with `make`, missing ones are made and placed.
    `before` is the schedule the week's tasks were made under; it tells a carry-over from a
    flexible task carrying inside its period."""
    schedule = schedule_of(item)
    made: list[UUID] = []
    for week in weeks_in_play(weeks):
        result = rework(
            week_tasks_of(connection, user_id, item.id, week, before),
            item_slots(schedule, week, max(item.starts_on, week)),
            fixed_day(item.schedule_kind, schedule.weekday, item.day_of_month, week),
            today,
            item_slots_taken(connection, user_id, item.id),
        )
        rekey(connection, user_id, result.keys, item_slots_taken(connection, user_id, item.id))
        for task_id in result.remove:
            hide(connection, user_id, task_id)
        for task_id, day in result.moves.items():
            planner.Querier(connection).move_item_task(
                day=day, task_id=task_id, user_id=user_id, week=week
            )
        if make:
            new = [
                add_generated(connection, user_id, week, item.name, None, item.id, slot)
                for slot in result.make
            ]
            made += new
    if made:
        place_new_work(connection, user_id, made, today)


def weeks_in_play(weeks: OpenWeeks) -> tuple[date, ...]:
    return (weeks.current, weeks.next) if weeks.next_open else (weeks.current,)


def week_tasks_of(
    connection: Connection, user_id: UUID, item_id: UUID, week: date, before: ItemSchedule
) -> list[WeekTask]:
    carrying_in_period = period_start(before, week) if before.kind == "flexible" else week
    return [
        WeekTask(
            task_id=row.task_id,
            slot=(row.period_start, row.number),
            day=row.planned_day,
            done=row.state == "done",
            by_hand=row.placed_by_hand,
            own=row.carried_over == 0 or row.period_start == carrying_in_period,
        )
        for row in turnover.Querier(connection).list_item_tasks_in_week(
            recurring_item_id=item_id, user_id=user_id, week=week
        )
        if row.period_start is not None and row.number is not None
    ]


def item_slots_taken(connection: Connection, user_id: UUID, item_id: UUID) -> set[Slot]:
    return {
        (row.period_start, row.number)
        for row in tasks.Querier(connection).list_item_slots(
            recurring_item_id=item_id, user_id=user_id
        )
        if row.period_start is not None and row.number is not None
    }


def rekey(connection: Connection, user_id: UUID, keys: dict[UUID, Slot], taken: set[Slot]) -> None:
    """Gives tasks their new keys in two steps, first past every number in use and then into
    place, so two tasks trading keys never meet the unique index."""
    queries = tasks.Querier(connection)
    out_of_the_way = max((number for _, number in taken | set(keys.values())), default=0)
    for offset, (task_id, (start, _)) in enumerate(keys.items(), start=1):
        queries.set_task_slot(
            id=task_id, user_id=user_id, period_start=start, number=out_of_the_way + offset
        )
    for task_id, (start, number) in keys.items():
        queries.set_task_slot(id=task_id, user_id=user_id, period_start=start, number=number)


def fill_goal(
    connection: Connection, user_id: UUID, goal_id: UUID, weeks: OpenWeeks, today: date
) -> None:
    """A goal created, resumed, reopened or gone again, or its target raised: each open week
    gets the sessions it's missing. Last week's don't come back."""
    goal = goals.Querier(connection).get_goal(id=goal_id, user_id=user_id)
    if goal is None or goal.type != "building" or goal.status != "active":
        return
    made: list[UUID] = []
    for week in (weeks.current, weeks.next) if weeks.next_open else (weeks.current,):
        target = weekly_targets.Querier(connection).goal_weekly_target_for(
            goal_id=goal_id, user_id=user_id, effective_from=week
        )
        if target is None:
            continue
        existing = existing_slots(connection, user_id, week)
        made += make_sessions(connection, user_id, goal, target, week, today, existing)
    # The person just asked for this work, so it may go on today (#70).
    if made:
        place_new_work(connection, user_id, made, today)


def trim_goal(
    connection: Connection, user_id: UUID, goal_id: UUID, week: date, sessions: int
) -> None:
    """A target lowered: the open sessions that are now extra are removed, last in the week
    first, so the bank before any day, and then the latest day. A session that is done or set
    aside is never removed."""
    queries = turnover.Querier(connection)
    found = list(queries.list_goal_sessions_in_week(goal_id=goal_id, user_id=user_id, week=week))
    removable = [row for row in found if row.state == "open" and row.outcome is None]
    removable.sort(
        key=lambda row: (
            row.planned_day is not None,
            -(row.planned_day.toordinal() if row.planned_day else 0),
            -(row.number or 0),
        )
    )
    numbers = [
        number
        for owner, _, start, number in existing_slots(connection, user_id, week)
        if owner == goal_id and start == week
    ]
    parked = max([*numbers, REMOVED_FROM - 1])
    for row in removable[: max(0, len(found) - sessions)]:
        # Out of the way, so raising the target again can make this number anew.
        parked += 1
        tasks.Querier(connection).set_task_slot(
            id=row.task_id, user_id=user_id, period_start=week, number=parked
        )
        hide(connection, user_id, row.task_id)


def existing_slots(
    connection: Connection, user_id: UUID, week: date
) -> set[tuple[UUID | None, UUID | None, date, int]]:
    # A month's period starts up to five weeks before the week.
    rows = turnover.Querier(connection).list_generated_slots(
        user_id=user_id, period_start=week - timedelta(weeks=6)
    )
    return {
        (row.goal_id, row.recurring_item_id, row.period_start, row.number)
        for row in rows
        if row.period_start is not None and row.number is not None
    }


def active_goals(
    connection: Connection, user_id: UUID, week: date
) -> list[tuple[models.Goal, models.WeeklyTarget]]:
    targets = {
        target.goal_id: target
        for target in weekly_targets.Querier(connection).weekly_targets_for(
            user_id=user_id, effective_from=week
        )
    }
    return [
        (goal, targets[goal.id])
        for goal in goals.Querier(connection).list_goals(user_id=user_id)
        if goal.type == "building" and goal.status == "active" and goal.id in targets
    ]


def add_generated(
    connection: Connection,
    user_id: UUID,
    week: date,
    title: str,
    goal_id: UUID | None,
    item_id: UUID | None,
    slot: Slot,
) -> UUID:
    task = turnover.Querier(connection).add_generated_task(
        turnover.AddGeneratedTaskParams(
            id=uuid4(),
            user_id=user_id,
            title=title,
            origin="weekly_target" if goal_id is not None else "recurring_item",
            goal_id=goal_id,
            recurring_item_id=item_id,
            period_start=slot[0],
            number=slot[1],
        )
    )
    assert task is not None
    add_row(connection, user_id, task.id, week)
    return task.id


def mark_opened(connection: Connection, user_id: UUID, week: date) -> None:
    owner = users.Querier(connection).get_user(id=user_id)
    assert owner is not None
    if owner.planned_through_week is None or owner.planned_through_week < week:
        users.Querier(connection).set_planned_through_week(id=user_id, planned_through_week=week)
