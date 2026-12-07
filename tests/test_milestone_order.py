"""The milestone order on its own, without the database (spec `milestone-order`)."""

from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from app.db import models
from app.milestones.order import placed_by_date, reorder_allowed

GOAL = uuid4()
NOW = datetime(2026, 11, 18, tzinfo=UTC)


def milestone(
    position: int, target_date: date | None = None, status: str = "upcoming"
) -> models.Milestone:
    return models.Milestone(
        id=uuid4(),
        user_id=uuid4(),
        goal_id=GOAL,
        goal_type="building",
        position=position,
        measurable_line=f"Milestone {position}",
        target_date=target_date,
        status=status,
        created_at=NOW,
        updated_at=NOW,
        deleted_at=None,
    )


def ids(*rows: models.Milestone) -> list[UUID]:
    return [row.id for row in rows]


JAN_1 = date(2027, 1, 1)
FEB_1 = date(2027, 2, 1)
MAR_1 = date(2027, 3, 1)


# placed_by_date


def test_the_only_milestone_stays_where_it_is() -> None:
    only = milestone(1, FEB_1)

    assert placed_by_date([only], only.id) == ids(only)


def test_a_dated_one_goes_before_the_first_later_dated_one() -> None:
    jan, undated, mar, feb = (
        milestone(1, JAN_1),
        milestone(2),
        milestone(3, MAR_1),
        milestone(4, FEB_1),
    )

    assert placed_by_date([jan, undated, mar, feb], feb.id) == ids(jan, undated, feb, mar)


def test_with_no_later_dated_one_it_goes_last() -> None:
    mar, jan, undated = milestone(1, MAR_1), milestone(2, JAN_1), milestone(3)

    assert placed_by_date([mar, jan, undated], mar.id) == ids(jan, undated, mar)


def test_an_equal_date_goes_after_the_ones_already_there() -> None:
    first, later, same = milestone(1, FEB_1), milestone(2, MAR_1), milestone(3, FEB_1)

    assert placed_by_date([first, later, same], same.id) == ids(first, same, later)


def test_it_never_goes_before_a_hit_or_not_yet_one() -> None:
    hit = milestone(1, FEB_1, "hit")
    not_yet = milestone(2, MAR_1, "not_yet")
    upcoming = milestone(3, MAR_1)
    early = milestone(4, JAN_1)

    rows = [hit, not_yet, upcoming, early]
    assert placed_by_date(rows, early.id) == ids(hit, not_yet, early, upcoming)


def test_it_ignores_the_order_rows_arrive_in() -> None:
    jan, mar, feb = milestone(1, JAN_1), milestone(2, MAR_1), milestone(3, FEB_1)

    assert placed_by_date([feb, mar, jan], feb.id) == ids(jan, feb, mar)


# reorder_allowed


def test_the_current_order_is_allowed() -> None:
    rows = [milestone(1, JAN_1, "hit"), milestone(2), milestone(3, MAR_1)]

    assert reorder_allowed(rows, ids(*rows))


def test_an_undated_upcoming_one_can_move_among_the_upcoming_ones() -> None:
    hit, jan, mar, undated = (
        milestone(1, JAN_1, "hit"),
        milestone(2, JAN_1),
        milestone(3, MAR_1),
        milestone(4),
    )

    assert reorder_allowed([hit, jan, mar, undated], ids(hit, undated, jan, mar))
    assert reorder_allowed([hit, jan, mar, undated], ids(hit, jan, undated, mar))


def test_dated_upcoming_ones_keep_their_order() -> None:
    jan, undated, mar = milestone(1, JAN_1), milestone(2), milestone(3, MAR_1)

    assert not reorder_allowed([jan, undated, mar], ids(mar, undated, jan))


def test_nothing_goes_before_a_hit_or_not_yet_one() -> None:
    hit, not_yet, undated = milestone(1, status="hit"), milestone(2, status="not_yet"), milestone(3)

    assert not reorder_allowed([hit, not_yet, undated], ids(undated, hit, not_yet))
    assert not reorder_allowed([hit, not_yet, undated], ids(hit, undated, not_yet))


def test_hit_and_not_yet_ones_keep_their_order() -> None:
    first, second = milestone(1, status="hit"), milestone(2, status="hit")

    assert not reorder_allowed([first, second], ids(second, first))


def test_an_undated_hit_one_cannot_move() -> None:
    hit, undated_hit, upcoming = (
        milestone(1, status="hit"),
        milestone(2, status="hit"),
        milestone(3),
    )

    assert not reorder_allowed([hit, undated_hit, upcoming], ids(hit, upcoming, undated_hit))
