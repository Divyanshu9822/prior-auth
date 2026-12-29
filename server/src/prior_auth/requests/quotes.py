"""Finds chosen words on a page, whatever the line breaks between them."""

import re
from bisect import bisect_right


def find_words(body: str, quote: str) -> str | None:
    """Returns the words exactly as the page has them. Plain search, so no text can make it slow."""
    wanted = " ".join(quote.split())
    words, starts, at = [], [], 0
    for word in re.finditer(r"\S+", body):
        words.append(word)
        starts.append(at)
        at += len(word.group()) + 1
    found = " ".join(word.group() for word in words).find(wanted)
    if not wanted or found < 0:
        return None

    def place(position: int) -> int:
        n = bisect_right(starts, position) - 1
        return words[n].start() + position - starts[n]

    return body[place(found) : place(found + len(wanted) - 1) + 1]
