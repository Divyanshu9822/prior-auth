from datetime import date

import pytest

from prior_auth.documents.identity import pages_naming

BORN = date(1951, 8, 2)


@pytest.mark.parametrize(
    "page",
    [
        "Mary Sample, born 8/2/1951",
        "SAMPLE, MARY   DOB: 08/02/1951",
        "Name: Mary J. Sample\nBorn August 2, 1951",
        "mary sample 1951-08-02",
        "2 Aug 1951 Mary Sample",
    ],
)
def test_finds_the_patient(page: str) -> None:
    assert pages_naming(["cover page", page], "Mary Sample", BORN) == [False, True]


@pytest.mark.parametrize(
    "page",
    [
        "Mary Sample",
        "born 8/2/1951",
        "Mary Sampleton, born 8/2/1951",
        "Mary Sample, born 8/21/1951",
        "Mary Sample, born 2/8/1951",
    ],
)
def test_almost_is_not_enough(page: str) -> None:
    assert pages_naming([page], "Mary Sample", BORN) == [False]


def test_name_and_date_must_share_a_page() -> None:
    assert pages_naming(["Mary Sample", "8/2/1951"], "Mary Sample", BORN) == [False, False]
