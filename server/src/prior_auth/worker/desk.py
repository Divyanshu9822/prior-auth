"""What every kind of job gets to work with, and what it has to provide."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from prior_auth.ai.client import Answer
from prior_auth.config import Settings
from prior_auth.db import Conn
from prior_auth.documents.files import FileStore
from prior_auth.worker.queue import Job, Queue


class Ai(Protocol):
    @property
    def model(self) -> str: ...

    def ask(
        self, prompt: str, schema: dict[str, Any], longest: int = ..., seconds: float = ...
    ) -> Answer: ...


@dataclass(frozen=True, slots=True)
class Desk:
    settings: Settings
    queue: Queue
    files: FileStore
    ai: Ai | None
    # Jobs done in another way than usual. Only the demo has some.
    instead: Mapping[str, Task] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Task:
    """`run` does the slow work with no transaction open, then saves inside `queue.saving` and calls
    `queue.finish` last. `gave_up` runs after the last try and leaves things so a person can go on."""

    run: Callable[[Desk, Job], None]
    gave_up: Callable[[Conn, Job], None] = lambda conn, job: None
