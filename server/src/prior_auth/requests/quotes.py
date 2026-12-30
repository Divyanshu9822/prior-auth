"""Finds chosen words on a page, whatever the line breaks between them."""

import re
from bisect import bisect_right
from collections.abc import Iterator


def places(body: str, quote: str) -> Iterator[tuple[int, int]]:
    """Every place on the page that has these words."""
    wanted = " ".join(quote.split())
    words, starts, at = [], [], 0
    for word in re.finditer(r"\S+", body):
        words.append(word)
        starts.append(at)
        at += len(word.group()) + 1
    text = " ".join(word.group() for word in words)

    def place(position: int) -> int:
        n = bisect_right(starts, position) - 1
        return words[n].start() + position - starts[n]

    found = text.find(wanted) if wanted else -1
    while found >= 0:
        yield place(found), place(found + len(wanted) - 1) + 1
        found = text.find(wanted, found + 1)


def find_words(body: str, quote: str) -> str | None:
    """Returns the words exactly as the page has them. Plain search, so no text can make it slow."""
    found = next(places(body, quote), None)
    return body[slice(*found)] if found else None
