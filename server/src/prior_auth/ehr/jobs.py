"""Reading the patient's record from the EHR."""

from uuid import UUID

from prior_auth.db import Conn
from prior_auth.worker.desk import Desk, Task

TASKS: dict[str, Task] = {}


def add_due(desk: Desk, conn: Conn, clinic: UUID) -> None:
    """Adds what is due today for one clinic."""
