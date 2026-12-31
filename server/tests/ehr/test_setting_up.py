"""An administrator sets up the EHR on the screen, and what may never go wrong when it changes."""

import base64
import json
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs

import pytest
from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicNumbers
from cryptography.hazmat.primitives.hashes import SHA384
from fastapi.testclient import TestClient

from prior_auth.api.app import create_app
from prior_auth.config import Settings
from prior_auth.demo.people import DEMO_PASSWORD
from prior_auth.ehr import record, sign_in
from prior_auth.ehr.source import is_public
from prior_auth.worker.desk import Desk
from prior_auth.worker.run import add_due_jobs, open_desk, run_once
from tests.api.conftest import HEADERS, login
from tests.ehr.fake_ehr import BOTOX, FakeEhr


class Clinic:
    """A real clinic with no EHR on the server, its administrator, and the worker."""

    def __init__(self, client: TestClient, desk: Desk, owner: Any) -> None:
        self.client, self.desk, self.owner = client, desk, owner

    def save(self, url: str, confirm: str = DEMO_PASSWORD, **other: Any) -> Any:
        wanted = {"kind": "standard", "url": url, "confirm": confirm, **other}
        return self.client.post("/api/clinic/ehr", json=wanted)

    def connect(self, url: str, **other: Any) -> dict[str, Any]:
        assert self.save(url, **other).status_code == 202
        self.work("test_ehr")
        return self.shown()

    def shown(self) -> dict[str, Any]:
        found: dict[str, Any] = self.client.get("/api/clinic/ehr").json()
        return found

    def work(self, *kinds: str) -> None:
        self.desk.queue.kinds[:] = kinds
        while run_once(self.desk):
            pass

    def look_for_orders(self) -> None:
        self.owner.execute("delete from job where kind = 'find_orders'")
        add_due_jobs(self.desk)
        self.work("find_orders")

    def rows(self, query: str) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = self.owner.execute(query).fetchall()
        return found


@pytest.fixture
def clinic(settings: Settings, ehr: FakeEhr, owner: Any) -> Iterator[Clinic]:
    with TestClient(create_app(settings), headers=HEADERS) as demo:
        alex = login(demo, "alex")
    owner.execute("alter table instance disable trigger user")
    owner.execute("update instance set mode = 'real'")
    owner.execute("update patient set ehr_id = 'by-hand-' || id")
    owner.execute("update checklist set order_codes = %s", [[BOTOX]])
    real = settings.model_copy(update={"mode": "real", "ehr_hosts": "127.0.0.1"})
    desk = open_desk(real)
    with TestClient(create_app(real.model_copy()), headers=HEADERS) as client:
        assert client.post("/api/session", json=alex).status_code == 204
        yield Clinic(client, desk, owner)
    desk.queue.pool.close()


def test_new_settings_are_used_after_their_test(clinic: Clinic, ehr: FakeEhr) -> None:
    assert clinic.shown()["status"] == "not_set_up"
    assert not clinic.client.get("/api/session").json()["reads_ehr"]
    assert clinic.save(ehr.url).status_code == 202
    waiting = clinic.shown()
    assert (waiting["status"], waiting["testing_new"]) == ("not_set_up", True)
    assert clinic.save(ehr.url).status_code == 409
    clinic.work("test_ehr")
    now = clinic.shown()
    assert (now["status"], now["source"], now["address"]) == ("connected", "screen", ehr.url)
    assert now["settings"]["url"] == ehr.url
    assert clinic.client.get("/api/session").json()["reads_ehr"]
    clinic.look_for_orders()
    assert clinic.shown()["orders"]["outcome"] == "all"
    assert len(clinic.rows("select from patient where mrn like 'TEST-0%'")) == 3


def test_settings_that_fail_change_nothing(clinic: Clinic, ehr: FakeEhr) -> None:
    clinic.connect(ehr.url)
    now = clinic.connect(f"{ehr.url}/other")
    assert (now["address"], now["status"]) == (ehr.url, "connected")
    assert now["refused"]["outcome"] == "not_fhir"
    assert now["refused"]["settings"]["url"] == f"{ehr.url}/other"
    assert clinic.connect(ehr.url)["refused"] is None


def test_a_change_needs_the_password(clinic: Clinic, ehr: FakeEhr) -> None:
    assert clinic.save(ehr.url, confirm="wrong").status_code == 422
    assert not clinic.rows("select from ehr_connection")
    clinic.connect(ehr.url)
    path = "/api/clinic/ehr/disconnect"
    assert clinic.client.post(path, json={"confirm": "wrong"}).status_code == 422
    assert clinic.shown()["status"] == "connected"
    assert clinic.client.post(path, json={"confirm": DEMO_PASSWORD}).status_code == 204
    assert clinic.shown()["status"] == "not_set_up"
    assert clinic.client.post(path, json={"confirm": DEMO_PASSWORD}).status_code == 409


def test_the_key_signs_in_and_never_comes_back(
    clinic: Clinic, ehr: FakeEhr, monkeypatch: Any
) -> None:
    sign = {"token_url": "http://127.0.0.1/token", "client_id": "our-app"}
    assert clinic.save(ehr.url, **sign).status_code == 422
    made = clinic.client.post("/api/clinic/ehr/key")
    public = made.json()["public"]
    assert set(public) == {"kty", "alg", "key_ops", "kid", "n", "e"}
    assert "PRIVATE" not in made.text + clinic.client.get("/api/clinic/ehr").text
    kept = bytes(clinic.rows("select sealed from ehr_key")[0]["sealed"])
    assert b"PRIVATE" not in kept

    def answer(url: str, **options: Any) -> dict[str, Any]:
        claim = parse_qs(options["body"].decode())["client_assertion"][0]
        head, body, seal = claim.split(".")
        numbers = RSAPublicNumbers(number(public["e"]), number(public["n"]))
        numbers.public_key().verify(plain(seal), f"{head}.{body}".encode(), PKCS1v15(), SHA384())
        assert json.loads(plain(head))["kid"] == public["kid"]
        assert json.loads(plain(body))["iss"] == "our-app"
        return {"access_token": "good", "expires_in": 300}

    monkeypatch.setattr(sign_in, "fetch_json", answer)
    ehr.token = "good"
    assert clinic.connect(ehr.url, **sign)["status"] == "connected"
    assert clinic.save(ehr.url, token_url=sign["token_url"]).status_code == 422


def plain(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def number(text: str) -> int:
    return int.from_bytes(plain(text))


def test_the_same_id_in_another_ehr_is_another_person(
    clinic: Clinic, ehr: FakeEhr, monkeypatch: Any
) -> None:
    """The one mistake that must never happen: someone else's record under this patient's name."""
    clinic.connect(ehr.url)
    clinic.look_for_orders()
    clinic.work("fetch_record")
    before = clinic.rows("select id, name from patient where mrn = 'TEST-01'")[0]
    linked = "select ehr_id from patient where mrn = 'TEST-01'"
    assert clinic.rows(linked)[0]["ehr_id"] == "nora"
    with FakeEhr() as other:
        stranger = next(p for p in other.rows["Patient"] if p["id"] == "nora")
        other.put(
            "Patient",
            stranger
            | {
                "name": [{"use": "official", "family": "Stranger", "given": ["Sam"]}],
                "birthDate": "1990-01-01",
                "identifier": [{"type": {"coding": [{"code": "MR"}]}, "value": "TEST-55"}],
            },
        )
        # The same person as before, under another id.
        other.put(
            "Patient",
            stranger | {"id": "n-2"},
        )
        clinic.connect(other.url)
        assert not [path for _, path in other.asked if "Patient" in path]
        documents = "select count(*) as n from document d join patient p on p.id = d.patient_id where p.mrn = 'TEST-01'"
        held = clinic.rows(documents)[0]["n"]
        clinic.owner.execute(
            "update job set state = 'waiting', attempt = 0, run_after = now() where kind = 'fetch_record'"
        )
        clinic.work("fetch_record")
        assert clinic.rows(linked)[0]["ehr_id"] == "n-2"
        assert not [path for _, path in other.asked if "patient=nora" in path]
        assert clinic.rows(documents)[0]["n"] >= held
        clinic.look_for_orders()
        found = clinic.rows("select id, mrn, name from patient where ehr_id = 'nora'")
        assert [(p["mrn"], p["name"]) for p in found] == [("TEST-55", "Sam Stranger")]
        assert found[0]["id"] != before["id"]
    assert clinic.rows("select from audit_event where action like 'patients_unlinked:%'")


def test_ids_from_the_servers_ehr_are_not_used_with_a_new_one(clinic: Clinic, ehr: FakeEhr) -> None:
    """After an upgrade the app has not yet noted which EHR its patients came from."""
    clinic.desk.settings.ehr_url, clinic.desk.settings.ehr_kind = (
        "https://old.example/r4",
        "standard",
    )
    clinic.owner.execute(
        "update patient set ehr_id = 'old-1' where mrn = (select min(mrn) from patient)"
    )
    assert not clinic.rows("select from clinic where ehr_address is not null")
    clinic.connect(ehr.url)
    assert not [path for _, path in ehr.asked if "old-1" in path]
    clinic.look_for_orders()
    assert not clinic.rows("select from patient where ehr_id = 'old-1'")


def test_old_settings_keep_no_patient_ids(clinic: Clinic, ehr: FakeEhr) -> None:
    kept = "select state, patients from ehr_connection order by created_at"
    clinic.connect(ehr.url, patients=["nora"])
    clinic.connect(f"{ehr.url}/other", patients=["omar"])
    assert clinic.shown()["refused"]["settings"]["patients"] == ["omar"]
    clinic.connect(ehr.url, patients=["nora", "nora"])
    assert clinic.rows(kept) == [
        {"state": "ended", "patients": []},
        {"state": "refused", "patients": []},
        {"state": "in_use", "patients": ["nora"]},
    ]


def test_a_reading_from_the_earlier_ehr_is_not_saved(
    clinic: Clinic, ehr: FakeEhr, monkeypatch: Any
) -> None:
    clinic.connect(ehr.url)
    clinic.look_for_orders()
    read = record.read_record

    def slow(*given: Any) -> Any:
        reading = read(*given)
        clinic.owner.execute("update clinic set ehr_address = 'https://new.example' where ehr_address is not null")  # fmt: skip
        return reading

    monkeypatch.setattr(record, "read_record", slow)
    clinic.desk.queue.kinds[:] = ["fetch_record"]
    assert run_once(clinic.desk)
    assert clinic.rows("select error_code from job where error_code is not null") == [
        {"error_code": "EhrChanged"}
    ]
    assert not clinic.rows(
        "select from document d join patient p on p.id = d.patient_id where p.mrn like 'TEST-0%'"
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://ehr.example/r4", "https://me:secret@127.0.0.1/r4", "https://127.0.0.1/r4?key=1",
        "https://127.0.0.1/r4#x", "file:///etc/passwd", "https://", "https://127.0.0.1/a b",
        "https://not-on-the-list.example/r4",
    ],
)  # fmt: skip
def test_addresses_that_are_refused_at_once(clinic: Clinic, url: str) -> None:
    assert clinic.save(url).status_code == 422
    assert not clinic.rows("select from ehr_connection")


def test_without_a_list_nothing_inside_the_network_is_reached(clinic: Clinic, ehr: FakeEhr) -> None:
    """Otherwise the screen could be used to look around inside the clinic's own network."""
    clinic.desk.settings.ehr_hosts = ""
    now = clinic.connect(ehr.url)
    assert now["refused"]["outcome"] == "not_allowed"
    assert not ehr.asked
    clinic.desk.settings.ehr_hosts = "only-this.example"
    assert clinic.connect(ehr.url)["refused"]["outcome"] == "not_allowed"
    assert not ehr.asked
    for address in (
        "10.0.0.5",
        "127.0.0.1",
        "169.254.169.254",
        "::1",
        "::ffff:10.0.0.5",
        "fc00::1",
    ):
        assert not is_public(address)
    assert is_public("93.184.216.34")


def test_the_settings_of_the_server_still_work(clinic: Clinic, ehr: FakeEhr) -> None:
    settings = clinic.client.app.state.services.settings  # type: ignore[attr-defined]
    for one in (settings, clinic.desk.settings):
        one.ehr_url, one.ehr_kind = ehr.url, "standard"
    now = clinic.shown()
    assert (now["source"], now["status"], now["settings"]) == ("server", "not_tested", None)
    assert clinic.connect(ehr.url)["source"] == "screen"
    clinic.client.post("/api/clinic/ehr/disconnect", json={"confirm": DEMO_PASSWORD})
    assert clinic.shown()["source"] == "server"


def test_the_demo_never_connects(settings: Settings) -> None:
    with TestClient(create_app(settings), headers=HEADERS) as client:
        assert client.post("/api/session", json=login(client, "alex")).status_code == 204
        wanted = {"kind": "oracle", "url": "https://ehr.example/r4", "confirm": DEMO_PASSWORD}
        assert client.post("/api/clinic/ehr", json=wanted).status_code == 409
        assert client.post("/api/clinic/ehr/key").status_code == 409
