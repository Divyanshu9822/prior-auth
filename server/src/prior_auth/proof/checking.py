"""Code checks what the AI copied. A quote must be on its page, be about the item, and hold the number."""

import re
from typing import Any

from prior_auth.proof.facts import Fact, Item, Page
from prior_auth.proof.rules import ChoiceCheck, MedicinesCheck, StatementCheck
from prior_auth.proof.wording import has_word, quote_on, says, turned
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
DENIALS = ("no", "not", "none", "never", "denies", "denied", "without", "negative")
# Ways a note tells how a medicine went. Without one of them the result counts as not stated.
RESULTS = {
    "no_benefit": [
        "no benefit", "no help", "not help*", "didn't help", "no relief", "no effect", "no response",
        "no improvement", "not improve*", "not respond*", "not work*", "didn't work", "not effective",
        "without benefit", "without enough", "without relief", "without improvement", "without effect",
        "ineffective", "not enough", "inadequate*", "insufficient*", "minimal", "little", "lack of",
        "fail*", "unsuccessful*", "stopped working",
    ],
    "side_effects": [
        "side effect*", "adverse", "intoler*", "not tolerat*", "couldn't tolerate", "reaction*",
        "due to", "because of", "caused", "allerg*", "rash", "drows*", "dizz*", "fatigue", "sedat*",
        "nausea", "weight gain", "hypotens*", "bradycard*", "tingl*", "fog*",
    ],
    "cannot_take": [
        "contraindicat*", "cannot", "can't", "can not", "not take", "avoid*", "not a candidate",
        "unsafe", "not safe", "not suitable", "allerg*",
    ],
}  # fmt: skip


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
    found = quote_on(page.body, str(row.get("quote", "")))
    if not found or not SHORTEST <= len(found[0]) <= LONGEST:
        return None
    quote, lead = found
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
    if details.get("outcome") in RESULTS and not has_word(quote, RESULTS[details["outcome"]]):
        details["outcome"] = "not_stated"
    return Fact(page, quote, details, _is_doubtful(item, details, quote, lead + quote))


def _is_doubtful(item: Item, details: dict[str, Any], quote: str, sentence: str) -> bool:
    """True when the quote is real but may say something else than the AI made of it."""
    match item.check:
        case ChoiceCheck(meets=meets, said=said):
            choice = str(details.get("choice"))
            return choice in meets and not says_choice(quote, sentence, said.get(choice, []))
        case StatementCheck(words=words) if not says(sentence, words):
            return True
    number = details.get("number")
    if number is None:
        return False
    whole = "|".join(re.escape(text) for text in _written(float(number)))
    alone = rf"(?<![\w.])(?:{whole})(?![\w]|\.\d)"
    return turned(sentence, alone, only_limits=isinstance(item.check, MedicinesCheck))


def says_choice(quote: str, sentence: str, words: list[str]) -> bool:
    """Words such as "no" show an answer by themselves. Any other must not have a "no" before it."""
    denials = [word for word in words if word in DENIALS]
    rest = [word for word in words if word not in DENIALS]
    return has_word(quote, denials) or (has_word(quote, rest) and says(sentence, rest))


def _written(number: float) -> list[str]:
    small = number.is_integer() and 0 <= number < len(SMALL)
    return [f"{number:g}", f"{number:,.0f}", *([SMALL[int(number)]] if small else [])]


def _keep_real_length(details: dict[str, Any], quote: str) -> None:
    """A length of time the quote does not hold becomes "not stated", and a person takes a look."""
    number, unit = details.pop("lasted"), details.get("unit")
    real = _is_number(number) and unit in UNITS and holds_length(quote, float(number), unit)
    details |= {"number": number, "unit": unit} if real else {"number": None, "unit": None}


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)
