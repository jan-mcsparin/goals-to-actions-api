"""The placing rule, by example (spec `planner`, "Where it puts things"). Pure code."""

import random
from dataclasses import replace
from datetime import date, timedelta
from uuid import UUID

import pytest

from app.planner import Group, Shift, place, place_with_leftover, replan

MON = date(2026, 11, 16)
TUE, WED, THU, FRI, SAT, SUN = (MON + timedelta(days=n) for n in range(1, 7))
WEEK = [MON, TUE, WED, THU, FRI, SAT, SUN]


def ids(count: int, start: int = 1) -> tuple[UUID, ...]:
    return tuple(UUID(int=start + n) for n in range(count))


def days_of(group: Group, first_day: date = MON, load: dict[date, int] | None = None) -> list[date]:
    placed = place(MON, first_day, load or {}, [group])
    by_task = {placement.task_id: placement.day for placement in placed}
    return [by_task[task_id] for task_id in group.task_ids if task_id in by_task]


def test_three_sessions_over_a_whole_week_go_monday_wednesday_friday() -> None:
    assert days_of(Group(ids(3))) == [MON, WED, FRI]


def test_spreading_starts_where_the_chosen_days_are_lightest() -> None:
    assert days_of(Group(ids(3)), load={MON: 2}) == [TUE, THU, SAT]


def test_ties_between_starts_go_to_the_earlier_one() -> None:
    assert days_of(Group(ids(3)), load={MON: 1, TUE: 1, SUN: 1}) == [MON, WED, FRI]


def test_one_task_goes_on_the_lightest_day() -> None:
    load = {day: 1 for day in WEEK} | {THU: 0}
    assert days_of(Group(ids(1)), load=load) == [THU]


def test_a_week_first_opened_on_wednesday_spreads_from_wednesday() -> None:
    # 5 days, 2 tasks: 2 apart, so Wed–Fri, Thu–Sat or Fri–Sun.
    assert days_of(Group(ids(2)), first_day=WED) == [WED, FRI]


def test_six_over_seven_go_one_a_day() -> None:
    assert days_of(Group(ids(6))) == [MON, TUE, WED, THU, FRI, SAT]


def test_more_tasks_than_days_go_one_a_day_and_the_rest_stay_unplaced() -> None:
    assert days_of(Group(ids(5)), first_day=SAT) == [SAT, SUN]


def test_more_tasks_than_days_go_one_a_day_however_full_the_days() -> None:
    assert days_of(Group(ids(4)), first_day=FRI, load={FRI: 3}) == [FRI, SAT, SUN]


def test_a_fixed_day_task_goes_on_its_day() -> None:
    assert days_of(Group(ids(1), fixed_days=(THU,))) == [THU]


def test_a_fixed_day_task_goes_on_its_day_however_full() -> None:
    assert days_of(Group(ids(1), fixed_days=(THU,)), load={THU: 9}) == [THU]


def test_a_fixed_day_task_whose_day_has_passed_goes_on_the_first_day() -> None:
    assert days_of(Group(ids(1), fixed_days=(MON,)), first_day=THU) == [THU]


def test_an_item_on_several_days_puts_each_task_on_its_own_day() -> None:
    assert days_of(Group(ids(2), fixed_days=(MON, THU))) == [MON, THU]
    assert days_of(Group(ids(2), fixed_days=(MON, THU)), first_day=WED) == [WED, THU]


def test_nothing_is_placed_with_no_day_left() -> None:
    assert place(MON, MON + timedelta(days=7), {}, [Group(ids(3))]) == []
    assert place(MON, MON + timedelta(days=7), {}, [Group(ids(1), fixed_days=(SUN,))]) == []


def test_the_empty_week_places_nothing() -> None:
    assert place(MON, MON, {MON: 3}, []) == []


def test_a_group_that_starts_on_friday_is_spread_from_friday() -> None:
    # 3 days, 2 tasks: 1 apart.
    assert days_of(Group(ids(2), starts_on=FRI)) == [FRI, SAT]


def test_new_work_for_a_group_with_tasks_goes_on_the_lightest_day_without_one() -> None:
    group = Group(ids(1), earlier_days=(MON, WED, FRI))
    assert days_of(group, first_day=THU, load={MON: 1, WED: 1, FRI: 1, THU: 2, SAT: 1}) == [SUN]


def test_new_work_for_a_group_with_tasks_takes_the_earlier_day_on_a_tie() -> None:
    group = Group(ids(2), earlier_days=(TUE,))
    assert days_of(group, first_day=WED, load={TUE: 1}) == [WED, THU]


def test_new_work_for_a_group_with_tasks_only_in_the_bank_goes_on_the_lightest_day() -> None:
    group = Group(ids(1), earlier_days=(None,))
    assert days_of(group, first_day=WED, load={WED: 2, THU: 1, FRI: 1}) == [SAT]


def test_when_every_day_left_holds_the_group_new_work_stays_unplaced() -> None:
    group = Group(ids(1), earlier_days=(SAT, SUN))
    assert days_of(group, first_day=SAT, load={SAT: 3, SUN: 1}) == []


def test_new_work_for_a_group_with_tasks_takes_only_the_free_days() -> None:
    group = Group(ids(3), earlier_days=(SAT,))
    assert days_of(group, first_day=FRI) == [FRI, SUN]


def test_two_goals_compete_for_the_lighter_days_in_order() -> None:
    first, second = Group(ids(3, 1)), Group(ids(3, 10))
    placed = {p.task_id: p.day for p in place(MON, MON, {}, [first, second])}
    assert [placed[i] for i in first.task_ids] == [MON, WED, FRI]
    assert [placed[i] for i in second.task_ids] == [TUE, THU, SAT]


def test_a_day_over_the_cap_still_takes_a_spread_task_when_it_is_lightest() -> None:
    load = {day: 9 for day in WEEK}
    assert days_of(Group(ids(1)), load=load) == [MON]


def random_groups(rng: random.Random) -> list[Group]:
    groups: list[Group] = []
    start = 1
    for _ in range(rng.randint(0, 5)):
        count = rng.randint(1, 9)
        fixed = tuple(sorted(rng.sample(WEEK, count))) if count <= 7 and rng.random() < 0.3 else ()
        earlier = tuple(rng.choice([None, *WEEK]) for _ in range(rng.randint(0, 3)))
        starts = rng.choice([None, *WEEK, SUN + timedelta(days=3)])
        groups.append(Group(ids(count, start), fixed, starts, earlier))
        start += 100
    return groups


def test_properties_hold_for_many_weeks() -> None:
    rng = random.Random(10)
    for _ in range(500):
        groups = random_groups(rng)
        first_day = MON + timedelta(days=rng.randint(-3, 8))
        load = {day: rng.randint(0, 6) for day in WEEK}
        placed = place(MON, first_day, load, groups)
        given = {task_id for group in groups for task_id in group.task_ids}
        assert {p.task_id for p in placed} <= given
        assert len({p.task_id for p in placed}) == len(placed)
        for p in placed:
            assert MON <= p.day <= SUN
            assert p.day >= first_day
        for group in groups:
            for p in placed:
                if p.task_id in group.task_ids and group.starts_on is not None:
                    assert p.day >= group.starts_on
        for group in groups:
            days = [p.day for p in placed if p.task_id in group.task_ids]
            if not group.fixed_days:
                assert len(set(days)) == len(days)
                assert not set(days) & set(group.earlier_days)
        assert place(MON, first_day, dict(load), list(groups)) == placed


def test_every_task_is_placed_while_a_free_day_is_left() -> None:
    rng = random.Random(11)
    left = [WED, THU, FRI, SAT, SUN]
    for _ in range(200):
        groups = [g for g in random_groups(rng) if g.starts_on is None]
        placed = place(MON, WED, {}, groups)
        assert len(placed) == sum(
            len(g.task_ids)
            if g.fixed_days
            else min(len(g.task_ids), len([d for d in left if d not in g.earlier_days]))
            for g in groups
        )


# Re-planning (spec `replan`): the same rule over the candidates, lifted, giving only the moves.


def test_replan_moves_a_session_off_a_crowded_day() -> None:
    a, b = ids(2)
    group = Group((a, b), earlier_days=(MON,))
    # From Thursday; Friday is crowded with hand placements, Monday's session is past.
    moves = replan(MON, THU, {FRI: 3}, [group], {a: FRI, b: SAT})

    assert moves == [Shift(a, FRI, THU)]


def test_replan_gives_no_moves_when_everything_is_where_the_rule_puts_it() -> None:
    first = replan(MON, MON, {}, [Group(ids(3))], dict.fromkeys(ids(3)))
    current = {move.task_id: move.to_day for move in first}

    assert replan(MON, MON, {}, [Group(ids(3))], dict(current)) == []


def test_replan_places_a_session_waiting_in_the_bank() -> None:
    (a,) = ids(1)
    assert replan(MON, WED, {}, [Group((a,))], {a: None}) == [Shift(a, None, WED)]


def test_replan_leaves_a_group_as_it_is_when_a_task_on_a_day_finds_none() -> None:
    a, b = ids(2)
    # A session moved by hand holds Sunday; only Saturday is free for two. Moving one would
    # put two of the goal's sessions on a day, and sending one to the bank is never done.
    group = Group((a, b), earlier_days=(SUN,))

    assert replan(MON, SAT, {}, [group], {a: SUN, b: SAT}) == []


def test_replan_leaves_a_bank_task_in_the_bank_when_no_day_is_free() -> None:
    a, b = ids(2)
    group = Group((a, b), earlier_days=(SUN,))

    assert replan(MON, SAT, {}, [group], {a: None, b: SAT}) == []


def test_a_group_left_as_it_is_still_counts_on_its_days() -> None:
    a, b, c = ids(3)
    stuck = Group((a, b), earlier_days=(SUN,))
    other = Group((c,))
    # Sunday holds the hand-moved session and the stuck group's other; Saturday only one.
    moves = replan(MON, SAT, {SUN: 1}, [stuck, other], {a: SUN, b: SAT, c: SUN})

    assert moves == [Shift(c, SUN, SAT)]


def test_replan_keeps_tasks_already_on_a_chosen_day_and_moves_only_the_rest() -> None:
    a, b, c = ids(3)
    # From Thursday, three sessions go Thu, Fri, Sat; Fri and Sat already hold one each.
    moves = replan(MON, THU, {SUN: 1}, [Group((a, b, c))], {a: FRI, b: SAT, c: SUN})

    assert moves == [Shift(c, SUN, THU)]


def test_replan_gives_the_only_free_day_to_a_task_on_a_day_before_one_in_the_bank() -> None:
    a, b = ids(2)
    # Saturday holds a session moved by hand and one the app put there; Sunday is free.
    group = Group((a, b), earlier_days=(SAT,))

    assert replan(MON, SAT, {}, [group], {a: None, b: SAT}) == [Shift(b, SAT, SUN)]


# After a wrap-up on the Thursday before (#95): the new week reaches back over Thu 12 to Sun 15.
WRAPPED_THU = MON - timedelta(days=4)
LEFT_FRI, LEFT_SAT, LEFT_SUN = (MON - timedelta(days=n) for n in (3, 2, 1))


def test_replan_spreads_everything_together_over_the_leftover_days_and_the_week() -> None:
    stretch = Group(ids(2, start=10))
    lifting = Group(ids(3, start=20))
    current = {
        task_id: MON + timedelta(days=n) for n, task_id in enumerate(ids(2, 10) + ids(3, 20))
    }

    # Fri 13 to Sun 22 is ten days, so five tasks go every other day, from the lighter start
    # (Tuesday holds one), the goal and the item taking turns.
    moves = replan(MON, LEFT_FRI, {TUE: 1}, [stretch, lifting], current)
    after = current | {move.task_id: move.to_day for move in moves}

    assert sorted(after[t] for t in stretch.task_ids) == [LEFT_SAT, WED]
    assert sorted(after[t] for t in lifting.task_ids) == [MON, FRI, SUN]


def test_replan_after_a_wrap_up_keeps_a_groups_tasks_on_different_days() -> None:
    lifting = Group(ids(4))

    moves = replan(MON, LEFT_SUN, {}, [lifting], dict.fromkeys(ids(4)))

    days = [move.to_day for move in moves]
    assert len(days) == len(set(days)) == 4


def test_the_leftover_spread_refuses_a_fixed_day_item() -> None:
    with pytest.raises(ValueError, match="fixed-day"):
        place_with_leftover(MON, LEFT_SAT, {}, [Group(ids(1), fixed_days=(TUE,))])


def test_the_leftover_spread_holds_its_rules_for_many_weeks() -> None:
    rng = random.Random(12)
    for _ in range(500):
        groups = [replace(group, fixed_days=()) for group in random_groups(rng)]
        first_day = MON - timedelta(days=rng.randint(1, 6))
        span = [first_day + timedelta(days=n) for n in range((SUN - first_day).days + 1)]
        load = {day: rng.randint(0, 6) for day in span}
        placed = place_with_leftover(MON, first_day, load, groups)
        given = {task_id for group in groups for task_id in group.task_ids}
        assert {p.task_id for p in placed} <= given
        assert len({p.task_id for p in placed}) == len(placed)
        for group in groups:
            days = [p.day for p in placed if p.task_id in group.task_ids]
            assert all(first_day <= day <= SUN for day in days)
            assert group.starts_on is None or all(day >= group.starts_on for day in days)
            assert len(set(days)) == len(days)
            assert not set(days) & set(group.earlier_days)
            free = [d for d in span if d not in group.earlier_days]
            free = [d for d in free if group.starts_on is None or d >= group.starts_on]
            assert len(days) == min(len(group.task_ids), len(free))
        assert place_with_leftover(MON, first_day, dict(load), list(groups)) == placed


def test_replan_leaves_a_leftover_day_that_already_holds_something() -> None:
    (a,) = ids(1)

    moves = replan(MON, LEFT_SAT, {LEFT_SAT: 1}, [Group((a,))], {a: None})

    assert moves == [Shift(a, None, LEFT_SUN)]


def test_replan_puts_nothing_on_a_leftover_day_before_the_group_starts() -> None:
    (a,) = ids(1)

    moves = replan(MON, LEFT_FRI, {}, [Group((a,), starts_on=MON)], {a: None})

    assert moves == [Shift(a, None, MON)]


def test_place_alone_never_reaches_before_monday() -> None:
    assert days_of(Group(ids(3)), first_day=WRAPPED_THU) == [MON, WED, FRI]
