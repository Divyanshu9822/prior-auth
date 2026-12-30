"""When nothing answers an item, the page that talks about the same thing is the best place to look."""

import re

from prior_auth.proof.checking import has_word
from prior_auth.proof.facts import Item, Page

ORDINARY = {"about", "after", "before", "between", "month", "other", "their", "there", "treatment", "treatments", "which", "years"}  # fmt: skip


def closest(item: Item, pages: list[Page]) -> Page | None:
    """The page with the most of the item's own words. The newest one wins a tie."""
    words = item.check.words if item.check else []
    if not words:
        words = sorted(set(re.findall(r"[a-z]{5,}", item.title.lower())) - ORDINARY)
    scored = [(sum(has_word(page.body, [word]) for word in words), page) for page in pages]
    best = max(scored, key=lambda pair: (pair[0], pair[1].day), default=(0, None))
    return best[1] if best[0] else None


def place(page: Page | None) -> dict[str, object] | None:
    return {"document_id": str(page.document), "page": page.number} if page else None
