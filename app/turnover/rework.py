"""Reworking one open week's tasks of a recurring item whose schedule changed (spec
`recurring-edit`). Pure code: no database, no clock.

The week's own tasks count towards what the new schedule is due there and take its slots;
extra open ones the app placed are removed, missing slots are made, and a fixed-day task moves
to its new day from today on. A carry-over from an earlier week is left alone."""

from collections.abc import Mapping, Set
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from app.turnover.due import Slot

# A task removed because a count went down keeps a number from here on: past any count a
# schedule can ask for (7 a week for an item, 14 for a goal), so it never blocks a slot when
# the count goes up again. A task the person deleted keeps its number, and isn't made again.
REMOVED_FROM = 100


@dataclass(frozen=True)
class WeekTask:
    """One of the item's tasks with a row in the week, done or open."""

    task_id: UUID
    slot: Slot
    day: date | None
    done: bool
    by_hand: bool
    own: bool  # False for a carry-over from an earlier week


@dataclass(frozen=True)
class Rework:
    keys: dict[UUID, Slot] = field(default_factory=dict)  # only the tasks whose key changes
    moves: dict[UUID, date] = field(default_factory=dict)
    remove: list[UUID] = field(default_factory=list)
    make: list[Slot] = field(default_factory=list)


def rework(
    week_tasks: list[WeekTask],
    wanted: list[Slot],
    days: Mapping[int, date],
    today: date,
    taken: Set[Slot] = frozenset(),
) -> Rework:
    """`wanted` is the new schedule's slots for the week, counted from its Monday; `days` a
    fixed-day item's day for each slot number (none for a flexible item); `taken` every key
    the item's other tasks hold, deleted ones included.

    A fixed-day item's tasks match by day first: a task already on a slot's day takes that
    slot, so dropping Monday from "Monday and Thursday" leaves Thursday's task alone. The rest
    take the free slots in `keep_order`."""
    own = sorted((t for t in week_tasks if t.own), key=keep_order)
    blocked = (set(taken) | {t.slot for t in week_tasks if not t.own}) - {t.slot for t in own}
    free = [slot for slot in wanted if slot not in blocked]

    # A slot's day is distinct from every other's, so a task matches one slot at most.
    on_its_day: dict[Slot, WeekTask] = {}
    for slot in free:
        day = days.get(slot[1])
        matching = [t for t in own if day is not None and t.day == day]
        if matching:
            on_its_day[slot] = matching[0]
    rest = [t for t in own if t not in on_its_day.values()]
    rest_slots = [slot for slot in free if slot not in on_its_day]
    staying, removed = split(rest, len(rest_slots))

    keys: dict[UUID, Slot] = {t.task_id: slot for slot, t in on_its_day.items() if t.slot != slot}
    holders = {t.slot: t for t in staying if t.slot in rest_slots}
    open_slots = [slot for slot in rest_slots if slot not in holders]
    in_use = set(taken) | {t.slot for t in week_tasks} | set(wanted)
    past = max((number for _, number in in_use), default=0)
    for t in staying:
        if t.slot in holders and holders[t.slot] is t:
            continue
        if open_slots:
            keys[t.task_id] = open_slots.pop(0)
        else:
            past += 1
            keys[t.task_id] = (t.slot[0], past)
    past = max(past, REMOVED_FROM - 1)
    for t in removed:
        past += 1
        keys[t.task_id] = (t.slot[0], past)

    moves = {}
    for t in [*on_its_day.values(), *staying]:
        day = days.get(keys.get(t.task_id, t.slot)[1])
        if day is not None and day >= today and not t.done and not t.by_hand and t.day != day:
            moves[t.task_id] = day
    return Rework(keys, moves, [t.task_id for t in removed], open_slots)


def keep_order(t: WeekTask) -> tuple[int, int]:
    """Who counts first: done, then placed by hand, then on a day (earliest first), then the
    bank. Removing goes the other way: the bank first, then the latest day."""
    if t.done:
        return (0, 0)
    if t.by_hand:
        return (1, 0)
    if t.day is not None:
        return (2, t.day.toordinal())
    return (3, 0)


def split(own: list[WeekTask], count: int) -> tuple[list[WeekTask], list[WeekTask]]:
    """The tasks that stay, and the open ones the app placed that are extra. Done and
    hand-placed tasks always stay, even past the count."""
    staying = own[:count]
    removed: list[WeekTask] = []
    for t in own[count:]:
        (staying if t.done or t.by_hand else removed).append(t)
    removed.reverse()
    return staying, removed
