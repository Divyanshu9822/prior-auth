"""What every kind of job gets to work with, and what it has to provide."""

from collections.abc import Callable
from dataclasses import dataclass

from prior_auth.ai.client import LocalAi
from prior_auth.config import Settings
from prior_auth.db import Conn
from prior_auth.documents.files import FileStore
from prior_auth.worker.queue import Job, Queue


@dataclass(frozen=True, slots=True)
class Desk:
    settings: Settings
    queue: Queue
    files: FileStore
    ai: LocalAi | None


@dataclass(frozen=True, slots=True)
class Task:
    """`run` does the slow work with no transaction open, then saves inside `queue.saving` and calls
    `queue.finish` last. `gave_up` runs after the last try and leaves things so a person can go on."""

    run: Callable[[Desk, Job], None]
    gave_up: Callable[[Conn, Job], None] = lambda conn, job: None
