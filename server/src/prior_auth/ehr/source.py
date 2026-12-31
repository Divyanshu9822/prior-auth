"""Which EHR a clinic uses. Its administrator sets it up on the screen. Without that, the settings of
the server count."""

from collections.abc import Callable
from dataclasses import dataclass, field
from ipaddress import ip_address
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from prior_auth.config import Settings
from prior_auth.db import Conn
from prior_auth.sealing import Sealer
from prior_auth.web import NotAllowed

SERVER = "server"

FIND = """
select c.id, c.kind, c.url, c.token_url, c.client_id, c.group_id, c.patients,
  k.id as key_id, k.sealed, k.key_name
from ehr_connection c left join ehr_key k on k.id = c.key_id
"""


def no_key() -> bytes:
    raise ValueError("there is no key")


@dataclass(frozen=True, slots=True)
class Ehr:
    # The id of the connection, or "server".
    id: str
    kind: Literal["standard", "oracle"]
    url: str
    token_url: str = ""
    client_id: str = ""
    key_id: str = ""
    key: Callable[[], bytes] = no_key
    group: str = ""
    patients: list[str] = field(default_factory=list)
    # Only the owner of the server may choose any address at all.
    hosts: frozenset[str] | None = None

    @property
    def address(self) -> str:
        return shown(self.url)

    @property
    def named(self) -> dict[str, str]:
        """Goes with every job, so a result counts only for the connection it is about."""
        return {"connection": self.id, "address": self.address}

    def check_host(self, url: str) -> None:
        if self.hosts and (urlsplit(url).hostname or "") not in self.hosts:
            raise NotAllowed("the address is not on the server's list")

    def may_connect(self, address: str) -> bool:
        """The address really connected to. One inside the clinic's network has to be on the list."""
        return self.hosts is None or bool(self.hosts) or is_public(address)


def is_public(address: str) -> bool:
    place = ip_address(address.partition("%")[0])
    return place.is_global and not place.is_multicast


def shown(url: str) -> str:
    """For the screens and the queue: without any name, password or key that was put in the address."""
    parts = urlsplit(url)
    place = parts.netloc.rpartition("@")[2]
    return f"{parts.scheme}://{place}{parts.path.rstrip('/')}" if place else ""


def allowed_hosts(settings: Settings) -> frozenset[str]:
    return frozenset(h.strip().lower() for h in settings.ehr_hosts.split(",") if h.strip())


def on_server(settings: Settings) -> Ehr | None:
    if not settings.ehr_url:
        return None
    return Ehr(
        SERVER, settings.ehr_kind, settings.ehr_url, settings.ehr_token_url, settings.ehr_client_id,
        settings.ehr_key_id, settings.ehr_key_file.read_bytes, settings.ehr_group,
        [p.strip() for p in settings.ehr_patients.split(",") if p.strip()],
    )  # fmt: skip


def in_use(conn: Conn, settings: Settings) -> Ehr | None:
    return _find(conn, settings, "where c.state = 'in_use'", []) or on_server(settings)


def in_testing(conn: Conn, settings: Settings, wanted: str) -> Ehr | None:
    return _find(conn, settings, "where c.state = 'testing' and c.id = %s", [wanted])


def _find(conn: Conn, settings: Settings, where: str, values: list[str]) -> Ehr | None:
    row = conn.execute(FIND + where, values).fetchone()
    if not row:
        return None

    def key() -> bytes:
        sealer = Sealer(settings.app_keys / "file_keys")
        return sealer.open(bytes(row["sealed"]), row["key_name"], UUID(str(row["key_id"])).bytes)

    return Ehr(
        str(row["id"]), row["kind"], row["url"], row["token_url"] or "", row["client_id"] or "",
        str(row["key_id"] or ""), key, row["group_id"] or "", row["patients"], allowed_hosts(settings),
    )  # fmt: skip
