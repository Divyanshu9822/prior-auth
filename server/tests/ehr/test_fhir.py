"""The reader: all pages, only this EHR, and never "nothing" when it could not look."""

import base64
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from cryptography.hazmat.primitives.hashes import SHA384
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

from prior_auth.ehr import sign_in
from prior_auth.ehr.coverage import clearly_covers
from prior_auth.ehr.fhir import Fhir, Found
from prior_auth.ehr.notes import signed
from prior_auth.ehr.words import same_name
from prior_auth.web import NoAnswer, check_encrypted
from tests.ehr.fake_ehr import FakeEhr, ago


def test_every_page_is_read(ehr: FakeEhr) -> None:
    found = Fhir(ehr.url).search("DocumentReference", {}, "nora")
    assert found.complete
    assert len(found.rows) == 5


def test_a_failed_search_is_not_an_empty_one(ehr: FakeEhr) -> None:
    assert Fhir(ehr.url).search("AllergyIntolerance", {}, "nora") == Found([], True)
    ehr.broken.add("AllergyIntolerance")
    assert Fhir(ehr.url).search("AllergyIntolerance", {}, "nora") == Found([], False)
    assert len([1 for _, path in ehr.asked if "Allergy" in path]) == 3


def test_a_refused_search_is_not_tried_again(ehr: FakeEhr) -> None:
    assert not Fhir(ehr.url).search("ServiceRequest", {}).complete
    assert len(ehr.asked) == 1


def test_a_slow_ehr_does_not_hold_the_job(ehr: FakeEhr) -> None:
    slow = Fhir(ehr.url)
    slow.until = 0
    assert slow.search("Condition", {}, "nora") == Found([], False)
    assert not ehr.asked


def test_records_of_another_patient_are_dropped(ehr: FakeEhr, monkeypatch: Any) -> None:
    monkeypatch.setattr(ehr, "search", lambda kind, query: ehr.rows[kind])
    rows = Fhir(ehr.url).search("Condition", {}, "nora").rows
    assert {row["subject"]["reference"] for row in rows} == {"Patient/nora"}


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:1/fhir/r4/Binary/x",
        "https://elsewhere.example/fhir/r4/Binary/x",
        "//elsewhere.example/fhir/r4/x",
        "/admin",
        "../r5/Patient/1",
        "Binary/%2e%2e/%2e%2e/admin",
        "Binary/%252e%252e/%252e%252e/admin",
        "file:///etc/passwd",
    ],
)
def test_nothing_outside_the_ehr_is_opened(ehr: FakeEhr, url: str) -> None:
    with pytest.raises(NoAnswer):
        Fhir(ehr.url, lambda: "secret").file(url, "text/plain")
    assert not ehr.asked


def test_one_job_never_holds_too_much(ehr: FakeEhr) -> None:
    fhir = Fhir(ehr.url)
    fhir.room = 500
    found = fhir.search("Condition", {}, "nora")
    assert not found.complete
    fhir.room = 0
    asked = len(ehr.asked)
    assert fhir.search("Observation", {}, "nora") == Found([], False)
    assert len(ehr.asked) == asked


def test_a_next_page_that_loops_ends(ehr: FakeEhr, monkeypatch: Any) -> None:
    loop = {
        "resourceType": "Bundle",
        "link": [{"relation": "next", "url": "Condition?patient=nora"}],
    }
    monkeypatch.setattr(Fhir, "_get", lambda self, url: loop)
    assert not Fhir(ehr.url).search("Condition", {}, "nora").complete


def test_the_token_is_signed_and_reused(tmp_path: Path, monkeypatch: Any) -> None:
    key = generate_private_key(65537, 2048)
    file = tmp_path / "key.pem"
    file.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    sent: list[bytes] = []

    def answer(url: str, **options: Any) -> Any:
        sent.append(options["body"])
        return {"access_token": "t1", "expires_in": 300}

    monkeypatch.setattr(sign_in, "fetch_json", answer)
    token = sign_in.SystemToken(
        "https://ehr.example/token", "app", file, "k1", "system/Patient.read"
    )
    assert [token(), token()] == ["t1", "t1"]
    assert len(sent) == 1

    head, claim, seal = sign_in.signed_claim(key, "k1", "app", "https://ehr.example/token").split(
        "."
    )
    key.public_key().verify(_bytes(seal), f"{head}.{claim}".encode(), PKCS1v15(), SHA384())
    assert json.loads(_bytes(head)) == {"alg": "RS384", "typ": "JWT", "kid": "k1"}
    found = json.loads(_bytes(claim))
    assert found["iss"] == found["sub"] == "app"
    assert 0 < found["exp"] - found["iat"] <= 300


def _bytes(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def test_the_token_goes_with_every_question() -> None:
    with FakeEhr(token="t1") as ehr:
        assert Fhir(ehr.url, lambda: "t1").search("Condition", {}, "nora").complete
        assert not Fhir(ehr.url, waits=()).search("Condition", {}, "nora").complete


def test_records_travel_encrypted() -> None:
    for url in (
        "https://ehr.example/r4",
        "http://127.0.0.1:9/r4",
        "http://host.docker.internal/r4",
    ):
        check_encrypted(url, "EHR")
    with pytest.raises(ValueError, match="https"):
        check_encrypted("http://ehr.example/r4", "EHR")


@pytest.mark.parametrize(
    ("row", "answer"),
    [
        ({"docStatus": "final"}, "yes"),
        ({"authenticator": {"display": "A"}}, "yes"),
        ({"docStatus": "preliminary", "authenticator": {"display": "A"}}, "no"),
        ({}, "unknown"),
    ],
)
def test_who_signed(row: dict[str, Any], answer: str) -> None:
    assert signed(row) == answer


def test_names_match_past_a_middle_name() -> None:
    patient = {"name": [{"given": ["Nora", "Q"], "family": "Example"}]}
    assert same_name("nora example", patient)
    assert not same_name("Nora Examples", patient)
    assert not same_name("", patient)


@pytest.mark.parametrize(
    ("plan", "extra", "clear"),
    [
        ("Medicare Part B", {}, True),
        ("Medicare Advantage", {}, False),
        ("Medicare Supplement Plan G", {}, False),
        ("Commercial", {}, False),
        ("Medicare Part B", {"status": "cancelled"}, False),
        ("Medicare Part B", {"period": {"end": ago(2)}}, False),
        ("Medicare", {"type": {"text": "Medicare", "coding": [{"system": "https://nahdo.org/sopt", "code": "111"}]}}, False),
    ],
)  # fmt: skip
def test_only_clear_coverage_counts(plan: str, extra: dict[str, Any], clear: bool) -> None:
    row = {"status": "active", "type": {"text": plan}, "payor": [{"display": plan}]} | extra
    assert clearly_covers("Medicare", Found([row]), date.today()) is clear
    assert not clearly_covers("Medicare", Found([row], False), date.today())
