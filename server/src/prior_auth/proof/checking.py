"""Code checks what the AI copied. A quote must be on its page, be about the item, and hold the number."""

import re
from typing import Any

from prior_auth.proof.facts import Fact, Item, Page
from prior_auth.requests.quotes import find_words

SHORTEST = 4
LONGEST = 600
SMALL = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
]
UNITS = {
    "hours": r"(?:h|hrs?|hours?)",
    "days": r"(?:d|days?)",
    "weeks": r"(?:w|wks?|weeks?)",
    "months": r"(?:mos?|months?)",
    "years": r"(?:y|yrs?|years?)",
}
DENIES = re.compile(r"\bden(y|ies|ied)\b", re.IGNORECASE)


def has_word(text: str, words: list[str]) -> bool:
    def pattern(word: str) -> str:
        return re.escape(word.removesuffix("*")) + ("" if word.endswith("*") else r"\b")

    return any(re.search(r"\b" + pattern(word), text, re.IGNORECASE) for word in words)


def holds_number(quote: str, number: float) -> bool:
    if number in {float(found) for found in re.findall(r"\d+(?:\.\d+)?", quote.replace(",", ""))}:
        return True
    spelled = [SMALL[int(number)]] if number.is_integer() and 0 <= number < len(SMALL) else []
    return has_word(quote, [*spelled, "a", "an"] if number == 1 else spelled)


def holds_length(quote: str, number: float, unit: str) -> bool:
    """The number must stand right before its unit, so 100 mg is never read as 100 months."""
    digits = re.escape(f"{number:g}")
    spelled = [SMALL[int(number)]] if number.is_integer() and 0 <= number < len(SMALL) else []
    amounts = "|".join([digits, *spelled, *(["an?"] if number == 1 else [])])
    until = r"(?:\s*(?:to|or|-)\s*\w+)?"
    return bool(
        re.search(
            rf"(?<![\w.])(?:{amounts}){until}\+?(?:\s*-\s*|\s*)(?:full\s+)?{UNITS[unit]}\b",
            quote,
            re.IGNORECASE,
        )
    )


def check_facts(
    items: list[Item], pages: list[Page], shown: set[int], answer: dict[str, Any]
) -> tuple[dict[str, list[Fact]], int]:
    """Returns the facts that hold, by item name, and how many were refused."""
    kept: dict[str, list[Fact]] = {}
    refused = 0
    for item in items:
        rows = answer.get(item.name)
        for row in rows if isinstance(rows, list) else []:
            fact = _check(item, pages, shown, row)
            if fact:
                kept.setdefault(item.name, []).append(fact)
            else:
                refused += 1
    return kept, refused


def _check(item: Item, pages: list[Page], shown: set[int], row: Any) -> Fact | None:
    if not isinstance(row, dict) or row.get("page") not in shown:
        return None
    page = pages[row["page"] - 1]
    quote = find_words(page.body, str(row.get("quote", "")))
    if not quote or not SHORTEST <= len(quote) <= LONGEST:
        return None
    details = {name: value for name, value in row.items() if name not in ("page", "quote")}
    if "lasted" in details:
        _keep_real_length(details, quote)
    if item.check:
        if item.check.words and not has_word(quote, item.check.words):
            return None
        if has_word(quote, item.check.not_words):
            return None
    for name in ("number", "since_year"):
        value = details.get(name)
        if value is not None and (not _is_number(value) or not holds_number(quote, float(value))):
            return None
    if details.get("number") is not None and DENIES.search(quote):
        return None
    if "name" in details and not find_words(quote.lower(), str(details["name"]).lower()):
        return None
    return Fact(page, quote, details)


def _keep_real_length(details: dict[str, Any], quote: str) -> None:
    """A length of time the quote does not hold becomes "not stated", and a person takes a look."""
    number, unit = details.pop("lasted"), details.get("unit")
    real = _is_number(number) and unit in UNITS and holds_length(quote, float(number), unit)
    details |= {"number": number, "unit": unit} if real else {"number": None, "unit": None}


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)
