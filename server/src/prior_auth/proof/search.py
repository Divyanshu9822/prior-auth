"""Asks about all pages, a batch at a time, and joins what holds."""

import time
from dataclasses import dataclass, field

from prior_auth.proof.asking import LONGEST_ANSWER, batches, schema_for, write_prompt
from prior_auth.proof.checking import check_facts
from prior_auth.proof.facts import Fact, Item, Page
from prior_auth.web import NoAnswer
from prior_auth.worker.desk import Ai

# Well inside the time a job may take, so nobody else takes it over.
MOST_SECONDS = 600


@dataclass(slots=True)
class Search:
    facts: dict[str, list[Fact]] = field(default_factory=dict)
    seconds: float = 0
    refused: int = 0
    # Pages the time was too short for.
    unread: list[Page] = field(default_factory=list)


def search(ai: Ai, items: list[Item], pages: list[Page], context: int) -> Search:
    found = Search()
    schema = schema_for(items)
    until = time.monotonic() + MOST_SECONDS
    # The newest pages first, because they matter most when the time runs out.
    waiting = list(batches(items, pages, context))
    while waiting:
        batch = waiting[-1]
        left = until - time.monotonic()
        try:
            if left <= 0:
                raise NoAnswer("out of time")
            answer = ai.ask(write_prompt(items, batch), schema, LONGEST_ANSWER, left)
        except NoAnswer:
            if time.monotonic() < until:
                raise
            unread = {number for batch in waiting for number, _ in batch}
            found.unread = [pages[number - 1] for number in sorted(unread)]
            break
        waiting.pop()
        kept, refused = check_facts(items, pages, {number for number, _ in batch}, answer.content)
        found.seconds += answer.seconds
        found.refused += refused
        for name, facts in kept.items():
            known = found.facts.setdefault(name, [])
            known.extend(fact for fact in facts if fact not in known)
    return found
