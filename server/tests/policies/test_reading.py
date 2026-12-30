import time

import pytest

from prior_auth.policies.compare import changes_between, has_words, marked, split_note
from prior_auth.policies.pages import NotReadable, _versions, read_page, watched
from prior_auth.policies.suggest import Item, checked
from tests.policies.pages import NEW_PAGE, NEW_RULES, OLD_PAGE, OLD_RULES


@pytest.mark.parametrize(
    "url",
    [
        "https://www.cms.gov.example.com/medicare-coverage-database/view/lcd.aspx?lcdid=1",
        "https://user@www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=1",
        "https://www.cms.gov:8443/medicare-coverage-database/view/lcd.aspx?lcdid=1",
        "http://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=1",
        "https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=1%26x",
        "https://www.cms.gov/example",
        "https://[broken",
        "https://localhost/",
    ],
)
def test_other_addresses_are_never_fetched(url: str) -> None:
    assert watched(url) is None


def test_a_medicare_page_is_rebuilt_from_its_numbers() -> None:
    found = watched(
        "https://WWW.cms.gov/medicare-coverage-database/view/lcd.aspx?LCDId=39857&ver=7&x=y"
    )
    assert found
    assert found.at("9").endswith("/view/lcd.aspx?lcdid=39857&ver=9")


def test_only_the_policy_is_read() -> None:
    text = read_page(OLD_PAGE).text
    assert OLD_RULES in text
    for left_out in ("SUPERSEDED", "Send email", "Ending date", "var x"):
        assert left_out not in text


def test_version_numbers_may_skip() -> None:
    page = read_page(OLD_PAGE)
    assert [version.label for version in page.versions] == ["7", "4"]
    assert page.current.label == "7"


@pytest.mark.parametrize("page", ["", "<html>Please accept the license</html>"])
def test_a_strange_page_is_not_trusted(page: str) -> None:
    with pytest.raises(NotReadable):
        read_page(page)


@pytest.mark.parametrize("piece", ["<tr>", "<tr", 'PublicVersionsView1"', "PublicVersionsView1"])
def test_a_huge_page_does_not_hold_the_worker(piece: str) -> None:
    begin = time.perf_counter()
    with pytest.raises(NotReadable):
        _versions(piece * (2_000_000 // len(piece)))
    assert time.perf_counter() - begin < 5


def test_changes_are_full_sentences_with_the_new_words_marked() -> None:
    before, _ = split_note(read_page(OLD_PAGE).text)
    after, note = split_note(read_page(NEW_PAGE).text)
    (change,) = changes_between(before, after)
    assert change.before in OLD_RULES
    assert change.after in NEW_RULES
    assert note.startswith("Six months removed.")
    old, new = marked(change)
    assert any(piece[1] for piece in old)
    assert " ".join(text for text, _ in new) == change.after


ITEMS = [Item("pain", "Pain for 3 months"), Item("repeat", "Better pain or movement for 6 months")]
GOOD = {
    "action": "edit",
    "item": 2,
    "new_text": "Better pain for 6 months",
    "policy_quote": "better pain for at least six months",
}


@pytest.mark.parametrize(
    "bad",
    [
        {"policy_quote": "better pain for at least two months"},
        {"policy_quote": "better"},
        {"item": 3},
        {"item": 0},
        {"item": None},
        {"new_text": None},
        {"new_text": ITEMS[1].wording},
        {"action": "delete"},
        {"action": "retire"},
    ],
)
def test_a_suggestion_must_point_to_the_policy_and_a_real_rule(bad: dict[str, object]) -> None:
    good = checked(GOOD, ITEMS, OLD_RULES, NEW_RULES)
    assert good
    assert good.item_key == "repeat"
    assert checked(GOOD | bad, ITEMS, OLD_RULES, NEW_RULES) is None


def test_line_breaks_do_not_hide_a_quote() -> None:
    assert has_words("At least\n six  months", "at least six months")
