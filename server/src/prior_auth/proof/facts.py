"""What the search works with: items, pages, and facts the AI copied from them."""

from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from prior_auth.proof.rules import Check


@dataclass(frozen=True, slots=True)
class Item:
    id: UUID
    name: str
    title: str
    wording: str
    check: Check | None


@dataclass(frozen=True, slots=True)
class Page:
    document: UUID
    number: int
    body: str
    title: str = ""
    written_on: date | None = None
    signed: bool = False
    handwritten: bool = False

    @property
    def counts(self) -> bool:
        """Only a signed page counts, and handwriting is always read by a person first."""
        return self.signed and not self.handwritten

    @property
    def day(self) -> date:
        return self.written_on or date.min


@dataclass(frozen=True, slots=True)
class Fact:
    page: Page
    quote: str
    details: dict[str, Any]
    # The words around the quote may turn its meaning, such as "denies" or "fewer than".
    doubt: bool = False

    @property
    def counts(self) -> bool:
        return self.page.counts and not self.doubt
