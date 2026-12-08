"""Weeks start on Monday and are named by the date of their Monday."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal


def week_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def current_week(today: date, closed_through_week: date | None) -> date:
    """The phone's week, or the week after the last one closed when that's later: after a
    wrap-up on Sunday night the current week is next week, and a flight west doesn't take
    it back."""
    this_week = week_of(today)
    if closed_through_week is not None:
        return max(this_week, closed_through_week + timedelta(weeks=1))
    return this_week


def leftover_from(week: date, wrapped_up_on: date | None) -> date | None:
    """The first of the days a wrap-up left before `week`'s Monday, which belong to `week`
    (spec `plan-next-week`, decision 2a): the wrap-up day, when it was in the week before.
    None otherwise."""
    if wrapped_up_on is not None and week - timedelta(weeks=1) <= wrapped_up_on < week:
        return wrapped_up_on
    return None


def week_done_in(day: date, current: date, wrapped_up_on: date | None) -> date:
    """The week something done on `day` is in, whenever it's sent: the current week for a
    day a wrap-up left, from the wrap-up day on; otherwise the day's own week."""
    start = leftover_from(current, wrapped_up_on)
    return current if start is not None and start <= day < current else week_of(day)


COMING_UP_WEEKS = 12


@dataclass(frozen=True)
class OpenWeeks:
    """The weeks a task can be in play: the current one and, once it's opened, the next."""

    current: date
    next_open: bool

    @property
    def next(self) -> date:
        return self.current + timedelta(weeks=1)

    @property
    def coming_up(self) -> list[date]:
        """The weeks Coming up shows: the 12 after the current one (spec `coming-up`)."""
        return [self.next + timedelta(weeks=n) for n in range(COMING_UP_WEEKS)]

    def week_for(self, day: date) -> date:
        """The week a task placed on `day`, from today on, is in: the day's own, or the
        current week for a day left over from a week closed early, as after a wrap-up on
        Thursday (spec `plan-next-week`, decision 2a). For a day that may be past, use
        `week_done_in`."""
        return max(week_of(day), self.current)

    def __contains__(self, week: object) -> bool:
        return week == self.current or (self.next_open and week == self.next)


def open_weeks(
    today: date, planned_through_week: date | None, closed_through_week: date | None
) -> OpenWeeks:
    current = current_week(today, closed_through_week)
    return OpenWeeks(current, planned_through_week is not None and planned_through_week > current)


WeekStatus = Literal["closed", "open", "notOpen"]


def week_status(week: date, weeks: OpenWeeks) -> WeekStatus:
    """Before the current week, closed; the current week, and next week once open, open; every
    later week hasn't opened (spec `any-week`)."""
    if week < weeks.current:
        return "closed"
    return "open" if week in weeks else "notOpen"
