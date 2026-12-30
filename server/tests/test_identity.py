from datetime import date

import pytest

from prior_auth.documents.identity import pages_filed, pages_naming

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


@pytest.mark.parametrize("name", ["Mary Q Sample", "Mary Quinn Sample", "Mary Sample Jr."])
def test_a_middle_name_may_be_left_out(name: str) -> None:
    pages = [
        "Mary Sample, born 8/2/1951",
        "Mary Quinn, born 8/2/1951",
        "Quinn Sample, born 8/2/1951",
    ]
    assert pages_naming(pages, name, BORN) == [True, False, False]


def test_name_and_date_must_share_a_page() -> None:
    assert pages_naming(["Mary Sample", "8/2/1951"], "Mary Sample", BORN) == [False, False]


@pytest.mark.parametrize(
    ("page", "cleared"),
    [
        ("Neurology visit. The patient reports 12 migraine days.", True),
        ("Patient: Mary Sample  DOB 8/2/1951", True),
        ("Patient: Pat Elsewhere\n12 migraine days", False),
        ("Name: Pat Elsewhere", False),
        ("D.O.B. 1/2/1948", False),
        ("D0B 1/2/1948", False),
        ("Pt: Mary Sample", False),
        ("", False),
    ],
)
def test_notes_filed_by_the_ehr(page: str, cleared: bool) -> None:
    assert pages_filed([page], "Mary Sample", BORN) == [cleared]
