"""Setting up the connection to the EHR. New settings are only tried here. The worker tests them, and
uses them when the test works."""

import base64
from datetime import datetime
from typing import Annotated, Any, Literal, Self
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from fastapi import APIRouter, HTTPException
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, model_validator

from prior_auth.access.people import Administrator, Confirmed, changing
from prior_auth.api.context import Services, Shared, note
from prior_auth.db import Conn, acting_as
from prior_auth.ehr.source import SERVER, allowed_hosts, on_server, shown
from prior_auth.sealing import Sealer
from prior_auth.web import check_encrypted
from prior_auth.worker.queue import add_job

router = APIRouter(tags=["clinic"])

KEY_BITS = 3072
WORKED = ("connected", "answered", "simulated", "all", "part")
ID = r"^[A-Za-z0-9.\-]{1,64}$"

type Kind = Literal["standard", "oracle"]
type Address = Annotated[str, Field(max_length=500)]

# A result counts only for the connection it is about, never for the one before it.
LATEST = """
select distinct on (kind) kind, coalesce(outcome, 'unfinished') as outcome, ended_at as at from job
where kind in ('find_orders', 'test_ehr') and state in ('done', 'failed') and input @> %s
order by kind, ended_at desc
"""

LAST_TEST = """
select id, state, input ->> 'new' as new from job where kind = 'test_ehr'
order by created_at desc, id desc limit 1
"""

NEWEST = """
select c.id, c.kind, c.url, coalesce(c.token_url, '') as token_url, coalesce(c.client_id, '') as client_id,
  coalesce(c.group_id, '') as "group", c.patients, c.state from ehr_connection c
"""


class Wiring(BaseModel):
    """The settings as someone typed them."""

    kind: Kind
    url: Address
    token_url: Address = ""
    client_id: Annotated[str, Field(max_length=200, pattern=r"^[!-~]*$")] = ""
    group: Annotated[str, Field(pattern=ID + "|^$")] = ""
    patients: Annotated[list[Annotated[str, Field(pattern=ID)]], Field(max_length=500)] = []


class NewConnection(Wiring, Confirmed):
    @model_validator(mode="after")
    def signs_in_fully_or_not_at_all(self) -> Self:
        if bool(self.token_url) != bool(self.client_id):
            raise ValueError("a sign-in needs an address and a client ID")
        return self


class Look(BaseModel):
    outcome: str
    at: datetime


class Refused(BaseModel):
    """The last settings that were tried, when their test failed. They were never used."""

    outcome: str
    settings: Wiring


class Key(BaseModel):
    created_at: datetime
    public: dict[str, Any]


class EhrConnection(BaseModel):
    kind: Literal["standard", "oracle", "simulated"] | None
    address: str
    source: Literal["screen", "server"] | None
    status: Literal["not_set_up", "not_tested", "connected", "not_connected"]
    testing: Literal["waiting", "running"] | None
    testing_new: bool
    test: Look | None
    orders: Look | None
    # Empty when the connection is set on the server, because the sign-in is known only there.
    settings: Wiring | None
    refused: Refused | None
    key: Key | None
    has_server_connection: bool
    hosts: list[str]


@router.get("/clinic/ehr")
def show_connection(shared: Shared, admin: Administrator) -> EhrConnection:
    with acting_as(shared.pool, admin.id) as conn:
        return _connection(conn, shared)


def _current(conn: Conn, shared: Services) -> tuple[dict[str, Any] | None, dict[str, str] | None]:
    """The connection set on the screen, if any, and what its jobs are named after."""
    row = conn.execute(NEWEST + "where c.state = 'in_use'").fetchone()
    if row:
        return row, {"connection": str(row["id"]), "address": shown(row["url"])}
    if shared.settings.mode == "demo":
        return None, {"connection": "demo", "address": ""}
    ehr = on_server(shared.settings)
    return None, ehr.named if ehr else None


def _connection(conn: Conn, shared: Services) -> EhrConnection:
    settings = shared.settings
    row, name = _current(conn, shared)
    looks = {}
    if name:
        rows = conn.execute(LATEST, [Jsonb(name)]).fetchall()
        looks = {found["kind"]: Look(outcome=found["outcome"], at=found["at"]) for found in rows}
    newest = max(looks.values(), key=lambda look: look.at, default=None)
    status = "not_set_up" if not name else "not_tested"
    if newest:
        status = "connected" if newest.outcome in WORKED else "not_connected"
    last = conn.execute(LAST_TEST).fetchone()
    testing = last if last and last["state"] in ("waiting", "running") else None
    kind: Any = row["kind"] if row else None
    if name and not row:
        kind = "simulated" if settings.mode == "demo" else settings.ehr_kind
    return EhrConnection.model_validate(
        {
            "kind": kind,
            "address": name["address"] if name else "",
            "source": "screen" if row else SERVER if name else None,
            "status": status,
            "testing": testing["state"] if testing else None,
            "testing_new": bool(testing and testing["new"]),
            "test": looks.get("test_ehr"),
            "orders": looks.get("find_orders"),
            "settings": row,
            "refused": _refused(conn),
            "key": _key(conn),
            "has_server_connection": on_server(settings) is not None,
            "hosts": sorted(allowed_hosts(settings)),
        }
    )


def _refused(conn: Conn) -> Refused | None:
    row = conn.execute(
        NEWEST
        + "where c.created_at > now() - interval '1 day' order by c.created_at desc, c.id desc limit 1"
    ).fetchone()
    if not row or row["state"] != "refused":
        return None
    job = conn.execute(
        "select outcome from job where kind = 'test_ehr' and input ->> 'new' = %s",
        [str(row["id"])],
    ).fetchone()
    outcome = (job and job["outcome"]) or "unfinished"
    return Refused(outcome=outcome, settings=Wiring.model_validate(row))


def _key(conn: Conn) -> Key | None:
    row = conn.execute(
        "select public_key, created_at from ehr_key order by created_at desc, id desc limit 1"
    ).fetchone()
    return Key(created_at=row["created_at"], public=row["public_key"]) if row else None


def _only_real(shared: Services) -> None:
    if shared.settings.mode == "demo":
        raise HTTPException(409, "The demo never connects to a real EHR.")


@router.post("/clinic/ehr/test", status_code=202)
def ask_for_test(shared: Shared, admin: Administrator) -> None:
    """The worker does the test, because the API has no way out to other systems."""
    with acting_as(shared.pool, admin.id) as conn:
        _, name = _current(conn, shared)
        if not name:
            raise HTTPException(409, "No EHR is set up.")
        last = conn.execute(LAST_TEST).fetchone()
        if last and last["state"] in ("waiting", "running"):
            return
        # Named after the test before it, so two clicks at once ask for only one.
        key = f"ehr-test:{admin.clinic_id}:{last['id'] if last else 'first'}"
        if add_job(
            conn,
            "test_ehr",
            key,
            clinic_id=admin.clinic_id,
            connection=name["connection"],
            address=name["address"],
        ):
            note(conn, shared, admin, "account", "ehr_test_asked")


@router.post("/clinic/ehr/key", status_code=201)
def make_key(shared: Shared, admin: Administrator) -> Key:
    """The EHR's team gets the public half. The private half is sealed at once and never shown."""
    _only_real(shared)
    name, private = uuid4(), generate_private_key(65537, KEY_BITS)
    numbers = private.public_key().public_numbers()
    public = {
        "kty": "RSA", "alg": "RS384", "key_ops": ["verify"], "kid": str(name),
        "n": _number(numbers.n), "e": _number(numbers.e),
    }  # fmt: skip
    pem = private.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    sealer = Sealer(shared.settings.app_keys / "file_keys")
    with acting_as(shared.pool, admin.id) as conn:
        conn.execute(
            """insert into ehr_key (id, clinic_id, public_key, sealed, key_name, created_by)
               values (%s, %s, %s, %s, %s, %s)""",
            [
                name, admin.clinic_id, Jsonb(public), sealer.seal(pem, name.bytes), sealer.key_name,
                admin.id,
            ],
        )  # fmt: skip
        made = _key(conn)
        note(conn, shared, admin, "account", "ehr_key_made")
    assert made  # noqa: S101
    return made


def _number(value: int) -> str:
    content = value.to_bytes((value.bit_length() + 7) // 8)
    return base64.urlsafe_b64encode(content).rstrip(b"=").decode()


def _checked(url: str, shared: Services, what: str) -> str:
    """Refused early, in plain words. The worker checks again when it connects."""
    url = url.strip().rstrip("/")
    try:
        check_encrypted(url, what)
        parts = urlsplit(url)
        fits = shown(url) == url and url.isascii() and " " not in url and parts.port != 0
    except ValueError:
        fits = False
    if not fits:
        raise HTTPException(
            422, f"The {what} address must start with https and have no name, password or question mark in it."
        )  # fmt: skip
    hosts = allowed_hosts(shared.settings)
    if (hosts and parts.hostname not in hosts) or (not hosts and parts.scheme != "https"):
        raise HTTPException(
            422, f"This server may not connect to {parts.hostname}. Ask the person who manages it."
        )
    return url


@router.post("/clinic/ehr", status_code=202)
def try_settings(wanted: NewConnection, shared: Shared, admin: Administrator) -> dict[str, UUID]:
    _only_real(shared)
    url = _checked(wanted.url, shared, "EHR")
    token_url = _checked(wanted.token_url, shared, "sign-in") if wanted.token_url else None
    new = uuid4()
    try:
        with changing(shared, admin, wanted.confirm) as conn:
            key = conn.execute(
                "select id from ehr_key order by created_at desc, id desc limit 1"
            ).fetchone()
            if token_url and not key:
                raise HTTPException(422, "Create a key first, and give it to the EHR's team.")
            conn.execute(
                """insert into ehr_connection (id, clinic_id, kind, url, token_url, client_id, key_id,
                     group_id, patients, created_by) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                [
                    new, admin.clinic_id, wanted.kind, url, token_url, wanted.client_id or None,
                    key["id"] if key and token_url else None, wanted.group or None,
                    list(dict.fromkeys(wanted.patients)), admin.id,
                ],
            )  # fmt: skip
            add_job(
                conn, "test_ehr", f"ehr-new:{new}", clinic_id=admin.clinic_id,
                connection=str(new), address=shown(url), new=str(new),
            )  # fmt: skip
            note(conn, shared, admin, "account", "ehr_change_asked")
    except UniqueViolation:
        raise HTTPException(409, "Other new settings are being tested. Wait a moment.") from None
    return {"id": new}


@router.post("/clinic/ehr/disconnect", status_code=204)
def disconnect(wanted: Confirmed, shared: Shared, admin: Administrator) -> None:
    with changing(shared, admin, wanted.confirm) as conn:
        done = conn.execute(
            "update ehr_connection set state = 'ended' where state = 'in_use'"
        ).rowcount
        if not done:
            raise HTTPException(409, "No EHR was connected on this screen.")
        note(conn, shared, admin, "account", "ehr_disconnected")
