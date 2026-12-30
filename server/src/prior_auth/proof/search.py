"""Asks about all pages, a batch at a time, and joins what holds."""

from dataclasses import dataclass, field

from prior_auth.ai.client import LocalAi
from prior_auth.proof.asking import LONGEST_ANSWER, batches, schema_for, write_prompt
from prior_auth.proof.checking import check_facts
from prior_auth.proof.facts import Fact, Item, Page


@dataclass(slots=True)
class Search:
    facts: dict[str, list[Fact]] = field(default_factory=dict)
    seconds: float = 0
    refused: int = 0


def search(ai: LocalAi, items: list[Item], pages: list[Page], context: int) -> Search:
    found = Search()
    schema = schema_for(items)
    for batch in batches(items, pages, context):
        answer = ai.ask(write_prompt(items, batch), schema, LONGEST_ANSWER)
        kept, refused = check_facts(items, pages, {number for number, _ in batch}, answer.content)
        found.seconds += answer.seconds
        found.refused += refused
        for name, facts in kept.items():
            known = found.facts.setdefault(name, [])
            known.extend(fact for fact in facts if fact not in known)
    return found
