"""A goal session's title (spec `session-names`). Pure code."""

import pytest

from app.goals.sessions import session_title


@pytest.mark.parametrize(
    ("unit", "title"),
    [
        ("lifting sessions", "Lifting session"),
        ("runs", "Run"),
        ("yoga classes", "Yoga class"),
        ("stories", "Story"),
        ("benches", "Bench"),
        ("pushes", "Push"),
        ("boxes", "Box"),
        ("glass", "Glass"),
        ("Pages", "Page"),
        ("swim", "Swim"),
        ("PT sessions", "PT session"),
        ("s", "S"),
    ],
)
def test_a_count_target_names_its_sessions_after_the_unit(unit: str, title: str) -> None:
    assert session_title("count", unit, "Be strong") == title


def test_an_amount_target_names_its_sessions_after_the_goal() -> None:
    assert session_title("amount", "miles", "Run: 10k") == "Run: 10k"
