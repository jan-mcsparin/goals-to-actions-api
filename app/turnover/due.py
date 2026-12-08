"""What a week is due, and how an unfinished task ends. Pure code: no database, no clock.

A generated task is named by `(period_start, number)`: the Monday of its week or period,
and which of that period's tasks it is (session 2 of 3). The pair is unique per goal or
item, so a week can't be filled twice. Callers read what exists first and make only the
pairs that are missing."""

import calendar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Literal

from app.weeks import week_of

Slot = tuple[date, int]
Ending = Literal["rolls_over", "lapses"]


@dataclass(frozen=True)
class ItemSchedule:
    """A recurring item's schedule, as the table keeps it. Weekdays run 1 (Monday) to 7, in
    week order."""

    kind: Literal["weekly", "monthly", "flexible"]
    starts_on: date
    weekdays: tuple[int, ...] = ()
    day_of_month: int | None = None
    times: int | None = None
    period: Literal["week", "two_weeks", "month"] | None = None


# When an unplanned next week opens on its own, by the setting (spec `plan-next-week`): days
# after the current week's Monday, and the hour. With `when_week_starts` it isn't opened
# early: it opens as the current week, on the first request in it.
OPENS_EARLY: dict[str, tuple[int, time]] = {
    "friday_evening": (4, time(18, 0)),
    "saturday_morning": (5, time(7, 0)),
    "sunday_evening": (6, time(18, 0)),
}


def next_week_opens_at(setting: str, current: date, zone: tzinfo | None) -> datetime | None:
    """The moment next week opens on its own during the current week, by the phone's clock;
    none when it waits for its Monday."""
    if setting not in OPENS_EARLY:
        return None
    days, hour = OPENS_EARLY[setting]
    return datetime.combine(current + timedelta(days=days), hour, tzinfo=zone)


def days_left(week: date, first_day: date) -> int:
    """How many days of the week are usable from `first_day`: all seven if it's on or
    before Monday, none if it's after the week."""
    return max(0, min(7, (week + timedelta(days=7) - first_day).days))


def goal_slots(sessions: int, week: date, first_day: date) -> list[Slot]:
    """A goal's sessions for a week. In the week it starts, or comes back midweek, at most one
    per day left, today included. `first_day` is the later of its start date and today."""
    return [(week, number) for number in range(1, min(sessions, days_left(week, first_day)) + 1)]


def item_slots(item: ItemSchedule, week: date, first_day: date) -> list[Slot]:
    """The tasks an item has in the period that `week` is in, or none if it isn't due.
    A flexible item's period task is the same for each week of the period, so a caller
    that skips what exists makes it once."""
    if item.kind in ("weekly", "monthly"):
        return [
            (week, number)
            for number, day in fixed_days(item, week).items()
            if day >= item.starts_on
        ]
    assert item.times is not None and item.period is not None
    if week < week_of(item.starts_on):
        return []
    start = period_start(item, week)
    if item.period == "week":
        count = min(item.times, days_left(week, first_day))
    else:
        count = item.times
    return [(start, number) for number in range(1, count + 1)]


def expected_sessions(sessions: int, week: date, start_date: date) -> int:
    """The sessions opening a later week would make for a goal: the rule opening uses, from
    the later of its start date and the week's Monday (spec `any-week`)."""
    return len(goal_slots(sessions, week, max(start_date, week)))


def expected_item_tasks(item: ItemSchedule, week: date) -> int:
    """The tasks opening a later week would make for an item. A flexible item's period tasks
    count in the first week of the period it exists in, where opening makes them; inside the
    period they roll over (spec `any-week`, decision 1)."""
    slots = item_slots(item, week, max(item.starts_on, week))
    first_week = {max(start, week_of(item.starts_on)) for start, _ in slots}
    return len(slots) if first_week == {week} else 0


def fixed_days(item: ItemSchedule, week: date) -> dict[int, date]:
    """A weekly or monthly item's days in `week`, by task number: a weekly item's Nth weekday
    is its task N; a monthly item has task 1 in the week its day falls in, and none in the
    others. A monthly day past a month's end is that month's last day."""
    if item.kind == "weekly":
        return {
            number: week + timedelta(days=weekday - 1)
            for number, weekday in enumerate(item.weekdays, start=1)
        }
    if item.kind == "monthly":
        assert item.day_of_month is not None
        for offset in range(7):
            day = week + timedelta(days=offset)
            if day.day == min(item.day_of_month, calendar.monthrange(day.year, day.month)[1]):
                return {1: day}
    return {}


def period_start(item: ItemSchedule, week: date) -> date:
    """The Monday that starts the flexible period `week` is in. A two-week period is
    anchored on the week of `starts_on`; a month is the weeks whose Monday falls in it."""
    if item.period == "two_weeks":
        anchor = week_of(item.starts_on)
        return anchor + timedelta(days=14 * ((week - anchor).days // 14))
    if item.period == "month":
        first = week.replace(day=1)
        return first + timedelta(days=(7 - first.weekday()) % 7)
    return week


def last_week_of_period(item: ItemSchedule, start: date) -> date:
    """The Monday of the last week of the period that starts on `start`."""
    if item.period == "two_weeks":
        return start + timedelta(weeks=1)
    if item.period == "month":
        week = start
        while (week + timedelta(weeks=1)).month == start.month:
            week += timedelta(weeks=1)
        return week
    return start


def ending(
    origin: str, item: ItemSchedule | None, period_start_: date | None, week: date
) -> Ending:
    """What closing `week` does to a task that is still unfinished (data model, "How a week
    ends"). A task added by hand and a fixed-day recurring task roll over; a weekly target's
    session lapses; a flexible item's task lapses at the end of its period and rolls over
    inside it."""
    if origin == "weekly_target":
        return "lapses"
    if origin == "recurring_item":
        assert item is not None and period_start_ is not None
        if item.kind == "flexible":
            return "lapses" if week >= last_week_of_period(item, period_start_) else "rolls_over"
    return "rolls_over"
