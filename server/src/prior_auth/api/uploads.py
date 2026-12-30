"""Limits how many files are being sent at once, so large files cannot fill the memory of the API."""

from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

EACH = 2
TOGETHER = 8


class Uploads:
    """Used only from the event loop, so it needs no lock."""

    def __init__(self) -> None:
        self.running: Counter[UUID] = Counter()

    @contextmanager
    def place(self, person: UUID) -> Iterator[bool]:
        """False when there is no room."""
        if self.running[person] >= EACH or self.running.total() >= TOGETHER:
            yield False
            return
        self.running[person] += 1
        try:
            yield True
        finally:
            self.running[person] -= 1
            if not self.running[person]:
                del self.running[person]
