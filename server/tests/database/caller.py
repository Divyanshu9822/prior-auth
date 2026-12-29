"""Runs a statement the way one part of the system would, inside a transaction that is thrown away."""

import hashlib
import os
from typing import Any
from uuid import uuid4

import psycopg

# These mean the test itself is wrong, so they never count as a refusal.
MISTAKES = {"42601", "42703", "42P01", "42883", "22P02", "42804", "42P10", "25P02"}


class Caller:
    def __init__(self, conn: psycopg.Connection[Any], ids: dict[str, str]) -> None:
        self.conn, self.ids = conn, ids
        self.person: str | None = None
        self.role = "app_api"

    def become(self, who: str) -> None:
        self.conn.execute("reset role")
        self.person = None
        if who in ("worker", "reader", "retention"):
            self.role = f"app_{who}"
            self._set("app.user_id", "")
            self._set("app.clinic_id", self.ids["clinic"])
        else:
            self.role = "app_api"
            self.person = self.ids[who] if who != "nobody" else None
            self._set("app.user_id", self.person or "")
            self._set("app.clinic_id", "")
        self.conn.execute(f"set role {self.role}")

    def _set(self, name: str, value: str) -> None:
        self.conn.execute("select set_config(%s, %s, true)", [name, value])

    def open_request(self, name: str) -> None:
        self._set("app.request_id", self.ids[name])

    def confirm_password(self) -> None:
        """Signs the person in and confirms their password, as the API does before a change."""
        token = os.urandom(32)
        self.leave_history()
        self.conn.execute("select start_session(%s)", [token])
        self.conn.execute("select password_confirmed(%s)", [token])

    def leave_history(self) -> None:
        kind = "job" if self.role != "app_api" else "user" if self.person else "system"
        clinic = self.ids["clinic"] if self.person or kind == "job" else None
        self.conn.execute(
            """insert into audit_event (clinic_id, area, actor_kind, actor_id, action, result, previous_hash, hash)
               values (%s, 'account', %s, %s, 'password_link_asked', 'ok', '\\x00', %s)""",
            [clinic, kind, self.person, hashlib.sha256(uuid4().bytes).digest()],
        )

    def run(self, command: str, *, history: bool = True) -> int:
        """Returns how many rows were touched. Raises what the database raises."""
        if history:
            self.leave_history()
        rows = self.conn.execute(command.format(**self.ids)).rowcount
        self.conn.execute("set constraints all immediate")
        return rows

    def is_refused(self, command: str, *, history: bool = True) -> bool:
        try:
            with self.conn.transaction():
                return self.run(command, history=history) == 0
        except psycopg.Error as error:
            if error.sqlstate in MISTAKES:
                raise
            return True
