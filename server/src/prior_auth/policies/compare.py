"""Finds what changed between two versions of a policy, in full sentences."""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

NOTE_STARTS = "Revision History Information"


@dataclass(frozen=True, slots=True)
class Change:
    before: str
    after: str


def split_note(text: str) -> tuple[str, str]:
    """The payer's own note about its changes is a hint, never the answer, so it is kept apart."""
    rules, found, note = text.rpartition(NOTE_STARTS)
    return (rules.strip(), note.strip()) if found else (text, "")


def sentences(text: str) -> list[str]:
    return [part for part in re.split(r"(?<=[.;:])\s+", " ".join(text.split())) if part]


def changes_between(before: str, after: str) -> list[Change]:
    old, new = sentences(before), sentences(after)
    match = SequenceMatcher(None, old, new, autojunk=False)
    return [
        Change(" ".join(old[i:j]), " ".join(new[k:m]))
        for tag, i, j, k, m in match.get_opcodes()
        if tag != "equal"
    ]


def marked(change: Change) -> tuple[list[tuple[str, bool]], list[tuple[str, bool]]]:
    """Both texts in pieces. True marks the words the other one does not have."""
    old, new = change.before.split(), change.after.split()
    before: list[tuple[str, bool]] = []
    after: list[tuple[str, bool]] = []
    for tag, i, j, k, m in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if old[i:j]:
            before.append((" ".join(old[i:j]), tag != "equal"))
        if new[k:m]:
            after.append((" ".join(new[k:m]), tag != "equal"))
    return before, after


def has_words(text: str, quote: str) -> bool:
    return " ".join(quote.split()).lower() in " ".join(text.split()).lower()
