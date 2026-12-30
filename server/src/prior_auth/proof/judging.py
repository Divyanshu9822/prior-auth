"""Does the proof meet the rule? Plain code decides, with the limits the checklist gives."""

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from prior_auth.proof.facts import Fact
from prior_auth.proof.rules import (
    Check,
    ChoiceCheck,
    DropCheck,
    MedicinesCheck,
    NumberCheck,
    StatementCheck,
)
from prior_auth.proof.wording import has_word, says

type Status = Literal["found", "not_met", "unclear", "missing", "could_not_check"]

DAYS = {"hours": 1 / 24, "days": 1.0, "weeks": 7.0, "months": 30.4375, "years": 365.25}
ALMOST = 0.02  # 2 months count as 60 days, 8 weeks as 56. Neither should fail over a rounding.
LONGEST_VALUE = 120
EARLIER = ["before", "baseline", "prior", "previous*", "initial*", "from", "was", "were", "had"]
OUTCOMES = {
    "no_benefit": "did not help",
    "side_effects": "stopped because of side effects",
    "cannot_take": "cannot take it",
    "helped": "helped",
    "not_stated": "result not stated",
}


@dataclass(frozen=True, slots=True)
class Verdict:
    status: Status
    proof: list[Fact] = field(default_factory=list)


def judge(check: Check | None, facts: list[Fact]) -> Verdict:
    if not facts:
        return Verdict("missing")
    if check is None:
        return Verdict("unclear", facts)
    good = [fact for fact in facts if fact.counts]
    if not good:
        return Verdict("unclear", facts)
    verdict = _weigh(check, good)
    if verdict.status == "not_met" and any(fact.doubt for fact in facts):
        return Verdict("unclear", facts)
    if verdict.status != "found":
        return verdict
    told = says if isinstance(check, StatementCheck) else has_word
    if not all(told(". ".join(f.quote for f in verdict.proof), group) for group in check.needs):
        return Verdict("unclear", verdict.proof)
    newest = max(fact.page.day for fact in verdict.proof)
    doubtful = [f for f in facts if not f.counts and f.page.day >= newest]
    if (
        doubtful
        and isinstance(check, NumberCheck | ChoiceCheck)
        and _weigh(check, doubtful).status != "found"
    ):
        return Verdict("unclear", [*verdict.proof, *doubtful])
    return verdict


def _weigh(check: Check, facts: list[Fact]) -> Verdict:
    match check:
        case NumberCheck():
            return _number(check, facts)
        case DropCheck():
            return _drop(check, facts)
        case ChoiceCheck():
            return _choice(check, facts)
        case StatementCheck():
            return _statement(check, facts)
        case MedicinesCheck():
            return _medicines(check, facts)


def _agree(passed: list[tuple[Fact, bool | None]]) -> Verdict:
    """Pages that disagree are never settled here. None means the page leaves it open."""
    answers = {answer for _, answer in passed if answer is not None}
    facts = [fact for fact, _ in passed]
    if len(answers) != 1:
        return Verdict("unclear", facts)
    clear = [fact for fact, answer in passed if answer is not None]
    return Verdict("found" if answers == {True} else "not_met", clear)


def _newest(facts: list[Fact]) -> list[Fact]:
    day = max(fact.page.day for fact in facts)
    return [fact for fact in facts if fact.page.day == day]


def _number(check: NumberCheck, facts: list[Fact]) -> Verdict:
    def passes(fact: Fact) -> bool | None:
        value = amount(check, fact)
        if value is None:
            return None
        slack = ALMOST if check.unit else 0
        low = check.at_least is None or value >= check.at_least * (1 - slack)
        return low and (check.at_most is None or value <= check.at_most * (1 + slack))

    return _agree([(f, passes(f)) for f in (_newest(facts) if check.newest_only else facts)])


def amount(check: NumberCheck, fact: Fact) -> float | None:
    number, unit = fact.details.get("number"), fact.details.get("unit")
    if check.unit is None:
        return number
    days = float(number) * DAYS[unit] if number is not None and unit in DAYS else _since(fact)
    return days / DAYS[check.unit] if days is not None else None


def _since(fact: Fact) -> float | None:
    """Counts from the last day it could mean, so it is never longer than the note says."""
    year, month = fact.details.get("since_year"), fact.details.get("since_month") or 12
    written = fact.page.written_on
    if not year or not written or not 1900 <= year <= written.year or not 1 <= month <= 12:
        return None
    return float(max((written - date(year, month, 28)).days, 0))


def _drop(check: DropCheck, facts: list[Fact]) -> Verdict:
    counts = [fact for fact in facts if fact.details.get("number") is not None]
    before = [fact for fact in counts if fact.details.get("when") == "before"]
    after = _newest(rest) if (rest := [f for f in counts if f not in before]) else []
    if not before or not after:
        return Verdict("unclear", facts)
    starts, ends = (_numbers(group) for group in (before, after))
    if len(starts) > 1 or len(ends) > 1 or min(starts) <= 0:
        return Verdict("unclear", [*before, *after])
    # On one page, or on a later one, the count from before has to be named as such.
    if before[0].page.day >= after[0].page.day and not has_word(before[0].quote, EARLIER):
        return Verdict("unclear", [*before, *after])
    down = 100 * (1 - min(ends) / min(starts))
    return Verdict("found" if down >= check.percent else "not_met", [before[0], after[0]])


def _numbers(facts: list[Fact]) -> set[float]:
    return {float(fact.details["number"]) for fact in facts}


def _choice(check: ChoiceCheck, facts: list[Fact]) -> Verdict:
    def passes(fact: Fact) -> bool | None:
        choice = fact.details.get("choice")
        return True if choice in check.meets else False if choice in check.fails else None

    chosen = _newest(facts) if check.newest_only else facts
    verdict = _agree([(fact, passes(fact)) for fact in chosen])
    open_answer = any(passes(f) is None and f.details.get("choice") != "not_clear" for f in chosen)
    return Verdict("unclear", chosen) if open_answer else verdict


def _statement(check: StatementCheck, facts: list[Fact]) -> Verdict:
    if not check.with_number:
        return Verdict("found", facts)
    scored = [fact for fact in facts if fact.details.get("number") is not None]
    return Verdict("found", _newest(scored)) if scored else Verdict("unclear", facts)


def _medicines(check: MedicinesCheck, facts: list[Fact]) -> Verdict:
    counted: dict[str, Fact] = {}
    fell_short = doubtful = False
    for fact in facts:
        kind = _class_of(check, str(fact.details.get("name", "")))
        outcome = fact.details.get("outcome")
        if not fact.details.get("for_this_condition") and outcome != "cannot_take":
            continue
        weeks = _weeks(fact.details)
        long_enough = weeks is not None and weeks >= check.weeks_each * (1 - ALMOST)
        if kind and (
            outcome in ("side_effects", "cannot_take") or (outcome == "no_benefit" and long_enough)
        ):
            counted.setdefault(kind, fact)
        elif outcome == "helped" or (kind and outcome == "no_benefit" and weeks is not None):
            fell_short = True
        else:
            doubtful = True
    if len(counted) >= check.different_classes:
        return Verdict("found", list(counted.values()))
    return Verdict("not_met" if fell_short and not doubtful else "unclear", facts)


def _class_of(check: MedicinesCheck, name: str) -> str | None:
    return next((kind for kind, names in check.classes.items() if has_word(name, names)), None)


def _weeks(details: dict[str, Any]) -> float | None:
    number, unit = details.get("number"), details.get("unit")
    return float(number) * DAYS[unit] / DAYS["weeks"] if number and unit in DAYS else None


def saved_value(check: Check | None, fact: Fact) -> dict[str, Any]:
    value: dict[str, Any] = {"text": shown_value(check, fact)}
    if isinstance(check, DropCheck):
        value |= {name: fact.details.get(name) for name in ("number", "when")}
    return value


def shown_value(check: Check | None, fact: Fact) -> str:
    """The short answer on screen. Built from checked parts, never from the AI's own words."""
    details = fact.details
    number = f"{details['number']:g}" if details.get("number") is not None else None
    match check:
        case NumberCheck(unit=None) if number:
            return check.shown_as.replace("{number}", number)
        case NumberCheck() if number and details.get("unit"):
            return f"{number} {details['unit']}"
        case DropCheck() if number:
            return f"{'Before' if details.get('when') == 'before' else 'After'}: {number}"
        case MedicinesCheck():
            length = f", {number} {details['unit']}" if number and details.get("unit") else ""
            outcome = OUTCOMES.get(str(details.get("outcome")), OUTCOMES["not_stated"])
            return f"{details.get('name')}{length}, {outcome}"
    short = " ".join(fact.quote.split())
    return short if len(short) <= LONGEST_VALUE else f"{short[: LONGEST_VALUE - 3].rstrip()}..."
