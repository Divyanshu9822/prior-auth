"""Database access. Every transaction says who is asking, and the database decides what they may do."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

type Conn = Connection[DictRow]
type Pool = ConnectionPool[Conn]


def open_pool(url: str, size: int = 10) -> Pool:
    options: dict[str, Any] = {"row_factory": dict_row}
    return ConnectionPool(url, kwargs=options, min_size=1, max_size=size, open=True, timeout=10)


@contextmanager
def nobody(pool: Pool) -> Iterator[Conn]:
    """A transaction with nobody signed in."""
    with pool.connection() as conn:
        conn.execute("select set_config('app.user_id', '', true)")
        yield conn


@contextmanager
def acting_as(pool: Pool, user_id: UUID) -> Iterator[Conn]:
    """A transaction for one signed-in person."""
    with pool.connection() as conn:
        become(conn, user_id)
        yield conn


def lock_record(conn: Conn, patient_id: UUID | None) -> None:
    """Until the transaction ends, no other job changes what is known from this patient's record."""
    conn.execute("select pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"ehr {patient_id}"])


def become(conn: Conn, user_id: UUID) -> None:
    conn.execute("select set_config('app.user_id', %s, true)", [str(user_id)])
