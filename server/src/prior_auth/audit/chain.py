"""The history. Each entry carries a keyed code of itself and the entry before it,
so a changed or missing entry breaks the chain. The key is never in the database."""

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from ipaddress import IPv4Address, IPv6Address
from typing import Any, Literal
from uuid import UUID

from psycopg import Connection
from psycopg.rows import DictRow

FIRST = bytes(32)

Area = Literal["request", "access", "checklist", "account"]
Result = Literal["ok", "refused", "failed"]


@dataclass(frozen=True, slots=True, kw_only=True)
class Entry:
    area: Area
    action: str
    clinic_id: UUID | None = None
    actor_id: UUID | None = None
    actor_kind: Literal["user", "job", "system"] = "user"
    patient_id: UUID | None = None
    request_id: UUID | None = None
    target_kind: str | None = None
    target_id: UUID | None = None
    source: str | None = None
    result: Result = "ok"


FIELDS = tuple(Entry.__dataclass_fields__)


def seal(key: bytes, previous: bytes, at: datetime, values: dict[str, Any]) -> bytes:
    plain = {name: None if values[name] is None else str(values[name]) for name in FIELDS}
    plain["at"] = at.astimezone(UTC).isoformat(timespec="microseconds")
    text = json.dumps(plain, sort_keys=True, separators=(",", ":"))
    return hmac.digest(key, previous + text.encode(), hashlib.sha256)


def record(conn: Connection[DictRow], key: bytes, entry: Entry) -> None:
    """Call last in a transaction: other history for the clinic waits until it ends."""
    tail = conn.execute("select hash, at from history_tail(%s)", [entry.clinic_id]).fetchone()
    assert tail is not None  # noqa: S101
    values = {name: getattr(entry, name) for name in FIELDS}
    values["previous_hash"] = tail["hash"]
    values["hash"] = seal(key, tail["hash"], tail["at"], values)
    names = ", ".join(values)
    marks = ", ".join(f"%({name})s" for name in values)
    conn.execute(f"insert into audit_event ({names}) values ({marks})", values)  # noqa: S608


@dataclass(frozen=True, slots=True)
class Check:
    entries: int
    broken: list[int]
    newest: str | None


def check_chains(conn: Connection[DictRow], key: bytes) -> Check:
    """Goes through every entry, and past a broken one, so one bad entry cannot hide the next."""
    last: dict[UUID | None, bytes] = {}
    entries, broken, newest = 0, [], None
    with conn.cursor(name="history") as rows:
        rows.execute("select * from audit_event order by id")
        for row in rows:
            previous = last.get(row["clinic_id"], FIRST)
            if isinstance(row["source"], IPv4Address | IPv6Address):
                row["source"] = str(row["source"])
            sealed = seal(key, row["previous_hash"], row["at"], row)
            if row["previous_hash"] != previous or not hmac.compare_digest(row["hash"], sealed):
                broken.append(int(row["id"]))
            entries += 1
            newest = row["hash"].hex()
            last[row["clinic_id"]] = row["hash"]
    return Check(entries, broken, newest)
