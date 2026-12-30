"""Adds a clinic. A real one starts with a single administrator, who gets an invite by email."""

import secrets
from datetime import date
from uuid import UUID, uuid4

import psycopg
from psycopg import Connection
from psycopg.rows import DictRow, dict_row

from prior_auth.access.mail import send_password_link
from prior_auth.access.passwords import token_hash
from prior_auth.audit.chain import Entry, record
from prior_auth.clinics.holidays import federal_holidays
from prior_auth.config import Settings

YEARS_AHEAD = 5


def add_clinic(conn: Connection[DictRow], name: str, time_zone: str) -> UUID:
    clinic_id = uuid4()
    conn.execute(
        "insert into clinic (id, name, time_zone) values (%s, %s, %s)", [clinic_id, name, time_zone]
    )
    this_year = date.today().year
    days = {
        day: title
        for year in range(this_year - 1, this_year + YEARS_AHEAD)
        for day, title in federal_holidays(year).items()
    }
    conn.cursor().executemany(
        "insert into closed_day (clinic_id, day, name) values (%s, %s, %s)",
        [(clinic_id, day, title) for day, title in days.items()],
    )
    return clinic_id


def set_up_clinic(settings: Settings, clinic: str, time_zone: str, person: str, email: str) -> None:
    token = secrets.token_urlsafe(32)
    with psycopg.connect(settings.owner_database, row_factory=dict_row) as conn:
        if conn.execute("select from clinic").fetchone() is not None:
            raise SystemExit("A clinic is already set up. Its administrator can add people.")
        clinic_id, user_id = add_clinic(conn, clinic, time_zone), uuid4()
        conn.execute(
            "insert into app_user (id, clinic_id, name, email) values (%s, %s, %s, %s)",
            [user_id, clinic_id, person, email],
        )
        conn.execute("insert into user_role values (%s, 'administrator')", [user_id])
        link = conn.execute(
            "select * from make_password_link(%s, %s)", [email, token_hash(token)]
        ).fetchone()
        assert link is not None  # noqa: S101
        record(
            conn,
            settings.history_key,
            Entry(
                area="account",
                action="clinic_set_up",
                actor_kind="system",
                clinic_id=clinic_id,
                target_kind="user",
                target_id=user_id,
            ),
        )
    if not send_password_link(settings, email, "invite", token):
        raise SystemExit(
            "The clinic is set up, but the email could not be sent. Open the sign-in page and choose "
            "Forgot password to get a new link."
        )
    print(f"{person} has been sent a link to choose a password.")
