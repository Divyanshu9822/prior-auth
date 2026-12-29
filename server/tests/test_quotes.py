from time import monotonic

import pytest

from prior_auth.requests.quotes import find_words

BODY = "Headache on 18 days\na month,  and\tmigraine on 12."


@pytest.mark.parametrize(
    ("quote", "found"),
    [
        ("18 days a month", "18 days\na month"),
        ("days a", "days\na"),
        ("and migraine", "and\tmigraine"),
        ("ache  on", "ache on"),
        ("12.", "12."),
        ("18 days a year", None),
        ("  ", None),
    ],
)
def test_line_breaks_do_not_matter(quote: str, found: str | None) -> None:
    assert find_words(BODY, quote) == found


def test_no_page_makes_it_slow() -> None:
    begin = monotonic()
    assert find_words("a " * 100_000, "a " * 900 + "b") is None
    assert monotonic() - begin < 0.5
