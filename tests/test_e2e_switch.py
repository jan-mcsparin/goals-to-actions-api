"""The `E2E` switch (spec `e2e-clock`): on only for `1`, and refused next to an HTTPS app, so it
can't be left on where the app is hosted."""

import pytest

from app.config import e2e

LOCAL = "http://localhost:5173"


def test_it_is_on_for_1() -> None:
    assert e2e("1", LOCAL) is True


@pytest.mark.parametrize("given", [None, "", "0", "true", "yes"])
def test_anything_else_is_off(given: str | None) -> None:
    assert e2e(given, LOCAL) is False


def test_the_api_wont_start_with_it_next_to_an_https_app() -> None:
    with pytest.raises(ValueError, match="local use only"):
        e2e("1", "https://goals-to-actions.jan-mcsparin.me")


def test_off_it_is_fine_next_to_an_https_app() -> None:
    assert e2e(None, "https://goals-to-actions.jan-mcsparin.me") is False
