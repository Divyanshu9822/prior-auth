"""What the words around a finding do to it: "denies", "fewer than", a number cut in half."""

import re

from prior_auth.requests.quotes import places

SENTENCE_ENDS = re.compile(r"[.!?;](?=\s)|\n\s*\n|\n\s*[-*\u2022]")
LONGEST_LEAD = 200
FEWER = re.compile(
    r"(?:\b(?:fewer|less|lower|under|below|at most|up to|no more|not more|almost|nearly|maximum(?: of)?)"
    r"(?:\s+than)?|<)\s*$",
    re.IGNORECASE,
)
# Right before a number, with at most two words between.
NOT_THIS = re.compile(
    r"\b(?:den(?:y|ies|ied)|not?|never|no longer|without)(?:\s+\w+){0,2}\s*$", re.IGNORECASE
)
# "No throbbing, nausea or light sensitivity" says no to the whole list.
NONE_OF_THESE = re.compile(
    r"\b(?:den(?:y|ies|ied)|no|not|never|without|negative for)\b(?:[\s,/]+[\w-]+){0,8}[\s,/]*$",
    re.IGNORECASE,
)


def pattern(word: str) -> str:
    """A word ending in * also matches longer words."""
    end = "" if word.endswith("*") else r"\b"
    return r"\b" + re.escape(word.removesuffix("*")) + end


def has_word(text: str, words: list[str]) -> bool:
    return any(re.search(pattern(word), text, re.IGNORECASE) for word in words)


def _cuts(body: str, start: int, end: int) -> bool:
    """Does the quote begin or end inside a word or a number? "155 units" is not in "1155 units"."""
    before, first, last, after = body[:start][-2:], body[start], body[end - 1], body[end : end + 2]
    return (
        (before[-1:].isalnum() and first.isalnum())
        or (last.isalnum() and after[:1].isalnum())
        or bool(first.isdigit() and re.search(r"\d[.,/]$", before))
        or bool(last.isdigit() and re.match(r"[.,/]\d", after))
    )


def quote_on(body: str, wanted: str) -> tuple[str, str] | None:
    """The quote as the page has it, and the start of its sentence."""
    for start, end in places(body, wanted):
        if not _cuts(body, start, end):
            lead = body[max(start - LONGEST_LEAD, 0) : start]
            ends = [found.end() for found in SENTENCE_ENDS.finditer(lead)]
            return body[start:end], lead[ends[-1] :] if ends else lead
    return None


def says(text: str, words: list[str]) -> bool:
    """Is one of these words there without a "no" in front of it?"""
    return any(
        not NONE_OF_THESE.search(_same_sentence(text[: found.start()]))
        for word in words
        for found in re.finditer(pattern(word), text, re.IGNORECASE)
    )


def _same_sentence(text: str) -> str:
    ends = [found.end() for found in SENTENCE_ENDS.finditer(text)]
    return text[ends[-1] :] if ends else text


def turned(text: str, number: str, *, only_limits: bool = False) -> bool:
    """Does the text say fewer than this number, or not this number, everywhere it stands?"""
    leads = [text[: found.start()] for found in re.finditer(number, text, re.IGNORECASE)]
    return bool(leads) and all(
        FEWER.search(lead) or (not only_limits and NOT_THIS.search(lead)) for lead in leads
    )
