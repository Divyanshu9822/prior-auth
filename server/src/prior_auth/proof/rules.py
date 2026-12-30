"""How a checklist item says, in data, what counts as proof. The limits live with the checklist,
never in the code. An item without a check still gets suggested pages, but a person has to judge them."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

type Unit = Literal["hours", "days", "weeks", "months", "years"]
Few = Annotated[list[Annotated[str, Field(min_length=1, max_length=60)]], Field(max_length=60)]


class Asked(BaseModel):
    """`ask` tells the AI what to list. A word ending in * also matches longer words.

    The quote must hold one of `words` and none of `not_words`. Every group in `needs` must
    show up somewhere in the proof, or a person has to look."""

    model_config = ConfigDict(extra="forbid")

    ask: Annotated[str, Field(min_length=1, max_length=600)]
    words: Few = []
    not_words: Few = []
    needs: Annotated[list[Few], Field(max_length=10)] = []


class NumberCheck(Asked):
    """A number within limits. With a unit, "3 years" and "since May 2022" are turned into it."""

    type: Literal["number"]
    at_least: float | None = None
    at_most: float | None = None
    unit: Unit | None = None
    newest_only: bool = True
    shown_as: str = "{number}"


class DropCheck(Asked):
    """A number that went down by at least this many percent after treatment."""

    type: Literal["drop"]
    percent: Annotated[float, Field(gt=0, le=100)]


class ChoiceCheck(Asked):
    """One of a few answers. An answer that neither meets nor fails is left to a person.

    `said` lists the words that show an answer. An answer that meets the rule counts only when the
    quote has one of them, so the AI's own reading is never enough."""

    type: Literal["choice"]
    choices: Annotated[dict[str, str], Field(min_length=1, max_length=8)]
    meets: Few
    fails: Few = []
    said: Annotated[dict[str, Few], Field(max_length=8)] = {}
    newest_only: bool = False


class StatementCheck(Asked):
    """Something the record has to say."""

    type: Literal["statement"]
    words: Annotated[Few, Field(min_length=1)]
    with_number: bool = False


class MedicinesCheck(Asked):
    """Medicines from enough different classes that did not work or cannot be taken."""

    type: Literal["medicines"]
    classes: Annotated[dict[str, Few], Field(min_length=1)]
    different_classes: Annotated[int, Field(ge=1, le=10)]
    weeks_each: Annotated[float, Field(ge=0)]


type Check = Annotated[
    NumberCheck | DropCheck | ChoiceCheck | StatementCheck | MedicinesCheck,
    Field(discriminator="type"),
]

_read: TypeAdapter[Check] = TypeAdapter(Check)


def check_in(rule: dict[str, Any]) -> Check | None:
    """A check this version does not know counts as none, so it can never pass by mistake."""
    try:
        return _read.validate_python(rule["check"]) if rule.get("check") else None
    except ValidationError:
        return None
