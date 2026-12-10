"""The planner (ADR-008, ADR-013): places recurring work on days, and nothing else.

`place` is the rule, pure code with no database or clock (spec `planner`, "Where it puts
things"). `place_new_work` is the hook opening a week and every change call."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import Connection

from app.db import planner
from app.turnover.due import ItemSchedule, fixed_days


@dataclass(frozen=True)
class Group:
    """The new tasks of one goal or item, to place together.

    `fixed_days` are a weekly or monthly item's days, one for each task. `starts_on` is the
    goal's or item's start, which nothing goes before. `earlier_days` are where the group's
    other sessions or recurring tasks this week already are (`None` for one in the bank; a task
    added by hand under the goal doesn't count): a group that has some takes the lightest day
    without one, rather than being spread."""

    task_ids: tuple[UUID, ...]
    fixed_days: tuple[date, ...] = ()
    starts_on: date | None = None
    earlier_days: tuple[date | None, ...] = ()


@dataclass(frozen=True)
class Placement:
    task_id: UUID
    day: date


def place(
    week: date, first_day: date, load: Mapping[date, int], groups: Sequence[Group]
) -> list[Placement]:
    """Where each group's tasks go, in the given order: each group sees the days as the
    earlier ones left them. `load` is how many tasks each day already holds. The cap is not
    consulted. A group puts at most one task on a day (a fixed-day item aside); what doesn't
    fit in the days left from `first_day` stays in the bank."""
    counts = {week + timedelta(days=n): load.get(week + timedelta(days=n), 0) for n in range(7)}
    placed: list[Placement] = []
    for group in groups:
        start = max(first_day, group.starts_on or first_day)
        days = [day for day in counts if day >= start]
        if not days:
            continue
        # days_for may return fewer days than tasks: the rest stay in the bank.
        for task_id, day in zip(group.task_ids, days_for(group, days, counts), strict=False):
            counts[day] += 1
            placed.append(Placement(task_id, day))
    return placed


@dataclass(frozen=True)
class Shift:
    """A task a re-plan moves: from its day (`None` for the bank) to another."""

    task_id: UUID
    from_day: date | None
    to_day: date


def replan(
    week: date,
    first_day: date,
    load: Mapping[date, int],
    groups: Sequence[Group],
    current: Mapping[UUID, date | None],
) -> list[Shift]:
    """Re-planning a week (spec `replan`): `place` over the candidates as if lifted, where
    `current` is each candidate's day (`None` for the bank) and `load` leaves them out. Gives
    the moves, and only where the day changes. Nothing goes to the bank: a group in which a
    task on a day finds none keeps all its days, and counts on them for the groups after."""
    ordered = [ahead_of_the_bank(group, current) for group in groups]
    stuck = [group for group in ordered if not fits(week, first_day, group, current)]
    counts = Counter(load)
    for group in stuck:
        counts.update(day for task_id in group.task_ids if (day := current[task_id]) is not None)
    free = [group for group in ordered if group not in stuck]
    chosen = {
        placement.task_id: placement.day
        for placement in place_with_leftover(week, first_day, counts, free)
    }
    return [move for group in free for move in fewest_moves(group, chosen, current)]


def place_with_leftover(
    week: date, first_day: date, load: Mapping[date, int], groups: Sequence[Group]
) -> list[Placement]:
    """`place` for re-planning. When `first_day` is before Monday, on a day a wrap-up left
    (#95), the groups' tasks are spread together, evenly, over every day from `first_day` to
    Sunday, the groups taking the days in turn in the given order. So neither the days the
    wrap-up left nor the week after them is left empty. A group still puts at most one task
    on a day, and nothing before its start; a task whose turn finds no such day goes on the
    lightest day that suits it, or stays in the bank. A fixed-day item is never re-planned
    (spec `replan`), so one here is a mistake in the caller."""
    if first_day >= week:
        return place(week, first_day, load, groups)
    if any(group.fixed_days for group in groups):
        raise ValueError("A fixed-day item is never re-planned onto the days a wrap-up left.")
    days = [
        first_day + timedelta(days=n) for n in range((week + timedelta(days=7) - first_day).days)
    ]
    counts = {day: load.get(day, 0) for day in days}
    taken = [set(group.earlier_days) for group in groups]
    waiting = in_turn(groups)
    placed: list[Placement] = []

    def put(index: int, task_id: UUID, day: date) -> None:
        placed.append(Placement(task_id, day))
        taken[index].add(day)
        counts[day] += 1

    for day in spread(len(waiting), days, dict(counts)) if waiting else []:
        turn = next((turn for turn in waiting if suits(groups[turn[0]], day, taken[turn[0]])), None)
        if turn is not None:
            waiting.remove(turn)
            put(*turn, day)
    for index, task_id in waiting:
        free = [day for day in days if suits(groups[index], day, taken[index])]
        if free:
            put(index, task_id, min(free, key=lambda day: (counts[day], day)))
    return placed


def in_turn(groups: Sequence[Group]) -> list[tuple[int, UUID]]:
    """Every group's tasks, one from each group in turn: the first of each, then the second."""
    rounds = max((len(group.task_ids) for group in groups), default=0)
    return [
        (index, group.task_ids[n])
        for n in range(rounds)
        for index, group in enumerate(groups)
        if n < len(group.task_ids)
    ]


def suits(group: Group, day: date, taken: set[date | None]) -> bool:
    """Whether a group may have a task on a day: not before its start, and none of its
    tasks there already."""
    return (group.starts_on is None or group.starts_on <= day) and day not in taken


def fewest_moves(
    group: Group, chosen: Mapping[UUID, date], current: Mapping[UUID, date | None]
) -> list[Shift]:
    """The group's chosen days, filled so that a task already on one stays: the rest take
    the days left over, in order."""
    placed = [task_id for task_id in group.task_ids if task_id in chosen]
    days_left = sorted(chosen[task_id] for task_id in placed)
    staying = []
    for task_id in placed:
        day = current[task_id]
        if day is not None and day in days_left:
            days_left.remove(day)
            staying.append(task_id)
    moving = [task_id for task_id in placed if task_id not in staying]
    return [
        Shift(task_id, current[task_id], day)
        for task_id, day in zip(moving, days_left, strict=True)
    ]


def ahead_of_the_bank(group: Group, current: Mapping[UUID, date | None]) -> Group:
    """The group's tasks on days first, by day, then those in the bank: when days run short,
    it's a bank task that finds none."""
    order = sorted(
        group.task_ids, key=lambda task_id: (current[task_id] is None, current[task_id] or date.min)
    )
    return replace(group, task_ids=tuple(order))


def fits(week: date, first_day: date, group: Group, current: Mapping[UUID, date | None]) -> bool:
    """Whether every one of the group's tasks now on a day would find a day. How many find
    one depends only on the days left and the group's earlier days, never on the load, so
    the group is placed on its own, the days a wrap-up left included."""
    placed = {placement.task_id for placement in place_with_leftover(week, first_day, {}, [group])}
    return all(task_id in placed for task_id in group.task_ids if current[task_id] is not None)


def days_for(group: Group, days: list[date], counts: dict[date, int]) -> list[date]:
    count = len(group.task_ids)
    if group.fixed_days:
        return [max(day, days[0]) for day in group.fixed_days]
    if group.earlier_days:
        return beside(count, set(group.earlier_days), days, dict(counts))
    return spread(count, days, dict(counts))


def spread(count: int, days: list[date], counts: dict[date, int]) -> list[date]:
    """`count` tasks spaced evenly over `days`, `len(days) // count` apart, from the start
    whose days hold the fewest tasks (ties to the earlier). More tasks than days: one on
    each day."""
    if count >= len(days):
        return list(days)
    step = len(days) // count
    starts = range(len(days) - (count - 1) * step)
    best = min(starts, key=lambda s: (sum(counts[days[s + k * step]] for k in range(count)), s))
    return [days[best + k * step] for k in range(count)]


def beside(
    count: int, taken: set[date | None], days: list[date], counts: dict[date, int]
) -> list[date]:
    """Each task on the lightest day that holds none of the group's tasks (ties to the
    earlier), while such a day is left."""
    chosen: list[date] = []
    for _ in range(count):
        free = [day for day in days if day not in taken]
        if not free:
            break
        day = min(free, key=lambda d: (counts[d], d))
        chosen.append(day)
        taken.add(day)
        counts[day] += 1
    return chosen


def place_new_work(
    connection: Connection, user_id: UUID, task_ids: list[UUID], first_day: date
) -> None:
    """Places the recurring tasks a week's opening, or a change, has just made, from
    `first_day` on, never before the week's Monday: the days a wrap-up left get no new
    recurring work. Anything else it's handed (a task added by hand) stays in the bank."""
    if not task_ids:
        return
    queries = planner.Querier(connection)
    context = list(queries.list_placement_context(user_id=user_id, task_ids=task_ids))
    for week in sorted({row.week for row in context}):
        new = [row for row in context if row.week == week]
        new_ids = {row.task_id for row in new}
        others = [
            row
            for row in queries.list_week_places(user_id=user_id, week=week)
            if row.task_id not in new_ids
        ]
        load = Counter(row.planned_day for row in others if row.planned_day is not None)
        start = max(first_day, week)
        for placement in place(week, start, load, groups_of(new, others, week)):
            queries.place_generated_task(
                planner.PlaceGeneratedTaskParams(
                    day=placement.day,
                    task_id=placement.task_id,
                    user_id=user_id,
                    week=week,
                    first_day=first_day,
                )
            )


def groups_of(
    new: list[planner.ListPlacementContextRow],
    others: list[planner.ListWeekPlacesRow],
    week: date,
) -> list[Group]:
    """One group per goal or item, in the order that decides who sees the lighter days first
    (spec `planner`, "The order")."""
    by_owner: dict[UUID, list[planner.ListPlacementContextRow]] = {}
    for row in new:
        by_owner.setdefault(owner_of(row.goal_id, row.recurring_item_id), []).append(row)
    ordered = sorted(by_owner.items(), key=lambda entry: turn_of(entry[1][0], entry[0]))
    return [
        Group(
            task_ids=tuple(row.task_id for row in rows),
            fixed_days=days_of_tasks(rows, week),
            starts_on=rows[0].starts_on,
            earlier_days=tuple(
                row.planned_day
                for row in others
                if row.origin != "by_hand" and (row.goal_id or row.recurring_item_id) == owner
            ),
        )
        for owner, rows in ordered
    ]


def days_of_tasks(rows: list[planner.ListPlacementContextRow], week: date) -> tuple[date, ...]:
    """A fixed-day item's day for each of its new tasks, by the task's number: Thursday for
    task 2 of a Monday and Thursday item. One whose number names no day this week (an edit
    left it a spare) takes the item's first."""
    first = rows[0]
    if first.item_kind not in ("weekly", "monthly"):
        return ()
    schedule = ItemSchedule(
        first.item_kind,  # type: ignore[arg-type]
        first.starts_on,
        weekdays=tuple(first.weekdays or ()),
        day_of_month=first.day_of_month,
    )
    days = fixed_days(schedule, week)
    if not days:
        return ()
    fallback = min(days.values())
    return tuple(days.get(row.number or 0, fallback) for row in rows)


def owner_of(goal_id: UUID | None, item_id: UUID | None) -> UUID:
    owner = goal_id or item_id
    assert owner is not None
    return owner


def turn_of(
    row: planner.ListPlacementContextRow, owner: UUID
) -> tuple[int, int, int, datetime, str]:
    """Fixed-day tasks; then maintenance (flexible items with no aspiration); then work under
    an active aspiration, by its position, goals before items; then the rest."""
    is_item = int(row.recurring_item_id is not None)
    if row.item_kind in ("weekly", "monthly"):
        rank = 0
    elif is_item and row.item_aspiration_id is None:
        rank = 1
    elif row.aspiration_position is not None:
        rank = 2
    else:
        rank = 3
    return (rank, row.aspiration_position or 0, is_item, row.made_at, str(owner))
