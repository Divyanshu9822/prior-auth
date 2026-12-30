"""Quotes are checked by code, and the limits in the checklist decide."""

import json
from datetime import date
from typing import Any
from uuid import uuid4

import pytest

from prior_auth.proof.asking import batches, schema_for, write_prompt
from prior_auth.proof.checking import check_facts, holds_length, holds_number
from prior_auth.proof.facts import Item, Page
from prior_auth.proof.judging import judge, shown_value
from prior_auth.proof.rules import check_in
from tests.conftest import LIBRARY

RULES = json.loads((LIBRARY / "medicare-j15-botox-chronic-migraine.json").read_text())["rules"]
CHECKS = {rule["key"]: check_in(rule) for rule in RULES}
NEW, OLD = date(2026, 11, 1), date(2026, 1, 5)


def item(key: str) -> Item:
    return Item(uuid4(), key, key, "wording", CHECKS.get(key))


def page(body: str, day: date | None = NEW, **more: Any) -> Page:
    return Page(uuid4(), 1, body, "Visit", day, **({"signed": True} | more))


def status(key: str, *rows: tuple[Page, dict[str, Any]]) -> str:
    """Each row is a page and what the AI said about it. The whole page is the quote unless given."""
    wanted, pages = item(key), [row[0] for row in rows]
    told = [{"page": n, "quote": p.body} | more for n, (p, more) in enumerate(rows, 1)]
    kept, _ = check_facts([wanted], pages, set(range(1, len(pages) + 1)), {key: told})
    return judge(wanted.check, kept.get(key, [])).status


def years(number: float | None, unit: str | None = "years", **more: Any) -> dict[str, Any]:
    return {"lasted": number, "unit": unit, "since_year": None, "since_month": None} | more


def test_every_library_rule_with_a_check_can_be_read() -> None:
    assert all(CHECKS[rule["key"]] for rule in RULES if "check" in rule)


@pytest.mark.parametrize(
    ("key", "text", "said", "expected"),
    [
        ("headache_days", "18 headache days a month", {"number": 18}, "found"),
        ("headache_days", "14 headache days a month", {"number": 14}, "not_met"),
        ("headache_days", "Headaches on most days", {"number": None}, "unclear"),
        ("headache_days", "18 migraine days a month", {"number": 18}, "missing"),
        ("headache_days", "18 headache days a month", {"number": 20}, "missing"),
        ("migraine_days", "Denies migraine on 12 days", {"number": 12}, "missing"),
        ("three_months", "Headaches for three years", years(3), "found"),
        ("three_months", "Headaches for 6 weeks", years(6, "weeks"), "not_met"),
        ("three_months", "Since May 2022", years(None, None, since_year=2022, since_month=5), "found"),
        ("three_months", "Since 2026", years(None, None, since_year=2026), "not_met"),
        ("migraine_hours", "Attacks last 6 to 12 hours", years(6, "hours"), "found"),
        ("pain", "moderate to severe pain", {"choice": "moderate"}, "found"),
        ("pain", "mild pain", {"choice": "mild"}, "not_met"),
        ("daily_life_score", "HIT-6 score 64", {"number": 64}, "found"),
        ("daily_life_score", "Cannot work", {"number": None}, "unclear"),
        ("signs", "throbbing with nausea", {}, "found"),
        ("signs", "throbbing pain", {}, "unclear"),
        ("cgrp", "Never had a CGRP drug", {"choice": "never"}, "found"),
        ("cgrp", "On Aimovig now", {"choice": "current"}, "unclear"),
        ("dose", "155 units over 31 sites", {"number": 155}, "found"),
        ("dose", "155 units", {"number": 155}, "unclear"),
        ("dose", "200 units over 40 sites", {"number": 200}, "not_met"),
        ("repeat_dose", "195 units", {"number": 195}, "found"),
        ("weeks_between", "every 12 weeks", years(12, "weeks"), "found"),
        ("weeks_between", "RTC 12 weeks", years(12, "weeks"), "missing"),
        ("weeks_between", "every 3 months", years(3, "months"), "found"),
        ("product", "Plan: Botox", {}, "found"),
        ("nothing_against", "Has myasthenia gravis", {"choice": "has_one"}, "unclear"),
    ],
)  # fmt: skip
def test_one_page(key: str, text: str, said: dict[str, Any], expected: str) -> None:
    assert status(key, (page(text), said)) == expected


@pytest.mark.parametrize("why", [{"signed": False}, {"handwritten": True}])
def test_unsigned_or_handwritten_is_never_found(why: dict[str, bool]) -> None:
    assert status("headache_days", (page("18 headache days", **why), {"number": 18})) == "unclear"


def test_pages_that_clash_are_unclear() -> None:
    high, low = (page("18 headache days"), {"number": 18}), (page("9 headache days"), {"number": 9})
    assert status("headache_days", high, low) == "unclear"


def test_the_newest_page_counts() -> None:
    before = (page("18 headache days", OLD), {"number": 18})
    assert status("headache_days", before, (page("6 headache days"), {"number": 6})) == "not_met"


def test_a_newer_unsigned_page_that_disagrees_leaves_doubt() -> None:
    signed = (page("18 headache days", OLD), {"number": 18})
    draft = page("6 headache days", signed=False)
    assert status("headache_days", signed, (draft, {"number": 6})) == "unclear"
    agrees = page("17 headache days", signed=False)
    assert status("headache_days", signed, (agrees, {"number": 17})) == "found"


def medicine(name: str, outcome: str, weeks: int | None = 10, own: bool = True) -> dict[str, Any]:
    return {
        "name": name, "lasted": weeks, "unit": "weeks" if weeks else None,
        "outcome": outcome, "for_this_condition": own,
    }  # fmt: skip


def test_two_medicines_from_two_classes() -> None:
    one = page("Amitriptyline 10 weeks, no help")
    two = page("Metoprolol 10 weeks, no help")
    same = page("Nortriptyline 10 weeks, no help")
    short = page("Metoprolol 3 weeks, no help")
    first = (one, medicine("Amitriptyline", "no_benefit"))
    assert status("two_medicines", first, (two, medicine("Metoprolol", "no_benefit"))) == "found"
    assert (
        status("two_medicines", first, (same, medicine("Nortriptyline", "no_benefit"))) == "unclear"
    )
    assert (
        status("two_medicines", first, (short, medicine("Metoprolol", "no_benefit", 3)))
        == "not_met"
    )
    pressure = medicine("Metoprolol", "no_benefit", own=False)
    assert status("two_medicines", first, (two, pressure)) == "unclear"
    assert status("two_medicines", first, (two, medicine("Propranolol", "no_benefit"))) == "unclear"


@pytest.mark.parametrize(("after", "expected"), [(8, "found"), (9, "not_met")])
def test_half_down(after: int, expected: str) -> None:
    before = (page("16 migraine days", OLD), {"number": 16, "when": "before"})
    now = (page(f"{after} migraine days"), {"number": after, "when": "after"})
    assert status("migraine_days_down", before, now) == expected
    assert status("migraine_days_down", now) == "unclear"


def test_a_rule_the_code_does_not_know_is_only_a_suggestion() -> None:
    assert check_in({"check": {"type": "from_the_future", "ask": "x"}}) is None
    assert status("written_by_the_clinic", (page("Seen by a dentist"), {})) == "unclear"


def test_a_quote_must_be_on_the_page_it_names() -> None:
    wanted, pages = item("headache_days"), [page("18 headache days"), page("nothing")]
    said = {"headache_days": [
        {"page": 2, "quote": "18 headache days", "number": 18},
        {"page": 3, "quote": "18 headache days", "number": 18},
        {"page": 1, "quote": "", "number": None},
        "nonsense",
    ]}  # fmt: skip
    assert check_facts([wanted], pages, {1, 2}, said) == ({}, 4)


def test_numbers_in_words() -> None:
    assert holds_number("for the past six months", 6)
    assert holds_number("1,200 units", 1200)
    assert not holds_number("180 days", 18)


@pytest.mark.parametrize(
    ("quote", "number", "unit", "expected"),
    [
        ("6 to 12 hours", 6, "hours", True),
        ("each 6-9 hrs", 6, "hours", True),
        ("about 6h", 6, "hours", True),
        ("x 3 yrs", 3, "years", True),
        ("the past six months", 6, "months", True),
        ("a 12-week trial", 12, "weeks", True),
        ("lasts an hour", 1, "hours", True),
        ("metoprolol, 100 mg daily for 5 months", 100, "months", False),
        ("got up to 75 mg in 2025", 75, "years", False),
        ("112 weeks", 12, "weeks", False),
    ],
)
def test_a_length_of_time_stands_next_to_its_unit(
    quote: str, number: float, unit: str, expected: bool
) -> None:
    assert holds_length(quote, float(number), unit) is expected


def test_a_dose_is_never_a_length_of_time() -> None:
    first = (page("Amitriptyline 10 weeks, no help"), medicine("Amitriptyline", "no_benefit"))
    dose = page("Metoprolol 100 mg daily, no help")
    said = medicine("Metoprolol", "no_benefit", 100) | {"unit": "months"}
    assert status("two_medicines", first, (dose, said)) == "unclear"


def test_long_records_are_split_and_nothing_is_lost() -> None:
    wanted = [item("headache_days")]
    pages = [page(" ".join(f"w{n}x{i}" for i in range(4000))) for n in range(3)]
    parts = list(batches(wanted, pages, 8192))
    assert len(parts) > 3
    longest = max(len(write_prompt(wanted, part)) for part in parts)
    assert longest + len(json.dumps(schema_for(wanted))) < (8192 - 3000) * 3 + 100
    for number, one in enumerate(pages, 1):
        text = " ".join(text for part in parts for n, text in part if n == number)
        assert all(word in text for word in one.body.split())


def test_values_never_use_the_ais_own_words() -> None:
    wanted = item("three_months")
    kept, _ = check_facts(
        [wanted], [page("Headaches for three years")], {1},
        {"three_months": [{"page": 1, "quote": "Headaches for three years"} | years(3)]},
    )  # fmt: skip
    assert shown_value(wanted.check, kept["three_months"][0]) == "3 years"
    assert shown_value(None, kept["three_months"][0]) == "Headaches for three years"


HOURS = {"unit": "hours", "since_year": None, "since_month": None}


@pytest.mark.parametrize(
    ("key", "body", "quote", "said", "expected"),
    [
        ("headache_days", "Denies 18 headache days a month.", "18 headache days a month", {"number": 18}, "unclear"),
        ("headache_days", "Fewer than 15 headache days a month.", "15 headache days a month", {"number": 15}, "unclear"),
        ("headache_days", "Up to 18 headache days a month.", "Up to 18 headache days a month", {"number": 18}, "unclear"),
        ("headache_days", "No nausea. 18 headache days a month.", "18 headache days a month", {"number": 18}, "found"),
        ("migraine_hours", "Each migraine lasts 2.4 hours.", "4 hours", {"lasted": 4} | HOURS, "missing"),
        ("migraine_hours", "Migraines last less than 4 hours.", "last less than 4 hours", {"lasted": 4} | HOURS, "unclear"),
        ("dose", "Plan: 1155 units over 31 sites", "155 units over 31 sites", {"number": 155}, "missing"),
        ("dose", "1155 was a typing mistake. Plan: 155 units over 31 sites", "155 units over 31 sites", {"number": 155}, "found"),
        ("pain", "Visit note. Pain is mild.", "Pain is mild", {"choice": "severe"}, "unclear"),
        ("pain", "The pain is not severe.", "pain is not severe", {"choice": "severe"}, "unclear"),
        ("pain", "Pain is 8 out of 10.", "Pain is 8 out of 10", {"choice": "severe"}, "found"),
        ("pain", "Pain is 3 out of 10.", "Pain is 3 out of 10", {"choice": "severe"}, "unclear"),
        ("cgrp", "Now taking erenumab monthly.", "Now taking erenumab monthly", {"choice": "never"}, "unclear"),
        ("nothing_against", "Has a nerve disease, a clotting disorder, an allergy to Botox and a skin infection.",
         "Has a nerve disease, a clotting disorder, an allergy to Botox and a skin infection", {"choice": "none"}, "unclear"),
        ("signs", "No throbbing, no nausea.", "No throbbing, no nausea", {}, "unclear"),
        ("signs", "Denies throbbing pain, nausea or sensitivity to light.", "throbbing pain, nausea or sensitivity to light", {}, "unclear"),
        ("signs", "Throbbing pain without nausea.", "Throbbing pain without nausea", {}, "unclear"),
        ("product", "No Botox is planned.", "No Botox is planned", {}, "unclear"),
    ],
)  # fmt: skip
def test_words_that_turn_a_finding(
    key: str, body: str, quote: str, said: dict[str, Any], expected: str
) -> None:
    assert status(key, (page(body), {"quote": quote} | said)) == expected


def test_a_medicine_that_helped_never_counts_as_failed() -> None:
    rows = [(page(f"{name} 10 weeks, helped a lot"), medicine(name, "no_benefit")) for name in ("Amitriptyline", "Metoprolol")]  # fmt: skip
    assert status("two_medicines", *rows) == "unclear"


def test_before_and_after_cannot_be_swapped_on_one_page() -> None:
    one = page("Now 14 migraine days. In spring there were 6 migraine days.")
    swapped = [
        (one, {"quote": "14 migraine days", "number": 14, "when": "before"}),
        (one, {"quote": "6 migraine days", "number": 6, "when": "after"}),
    ]
    assert status("migraine_days_down", *swapped) == "unclear"
