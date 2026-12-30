"""Brings the database up to date and sets the login each part of the system uses."""

from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql

from prior_auth.config import Settings, read_secret

SERVER = Path(__file__).parents[2]


class WrongMode(RuntimeError):
    """The settings say demo and the database says real, or the other way round."""


def migrate(settings: Settings) -> None:
    config = Config(str(SERVER / "alembic.ini"))
    config.attributes["url"] = settings.migration_database
    command.upgrade(config, "head")
    logins = (
        ("app_api", settings.api_keys),
        ("app_reader", settings.reader_keys),
        ("app_worker", settings.worker_keys),
        ("app_retention", settings.retention_keys),
    )
    with psycopg.connect(settings.owner_database) as conn:
        for role, folder in logins:
            login = sql.SQL("alter role {} login password {}")
            password = sql.Literal(read_secret(folder / "password"))
            conn.execute(login.format(sql.Identifier(role), password))
        conn.execute(
            "insert into instance (mode) values (%s) on conflict do nothing", [settings.mode]
        )
        check_mode(conn, settings.mode)


def check_mode(conn: psycopg.Connection, expected: str) -> None:
    row = conn.execute("select mode from instance").fetchone()
    found = row and (row["mode"] if isinstance(row, dict) else row[0])
    if found != expected:
        raise WrongMode(f"This is a {found} database, but the settings say {expected}.")
