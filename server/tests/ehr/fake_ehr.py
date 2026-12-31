"""A made-up EHR that speaks enough FHIR R4 for the tests. Every person in it is invented.

    with FakeEhr() as ehr:
        settings = settings.model_copy(update={"ehr_url": ehr.url, "ehr_kind": "standard"})

Nora has everything the Botox checklist asks for. Omar is missing his migraine days until
`ehr.doctor_answers()` adds a new note. Ruth has a private Medicare plan, so staff must decide."""

import base64
import json
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

from prior_auth.demo.pdf import one_page

BOTOX = "http://www.nlm.nih.gov/research/umls/rxnorm|860195"
GROUP = "botox-clinic"
PAGE = 2

NORA = ("nora", "Nora Example", "1968-03-14", "TEST-01")
OMAR = ("omar", "Omar Invented", "1975-11-02", "TEST-02")
RUTH = ("ruth", "Ruth Madeup", "1950-06-30", "TEST-03")

HISTORY = """Neurology visit
Patient: {name}  Born: {born}
Headaches for four years. {days}
Each migraine lasts 6 to 10 hours, throbbing, one-sided, with nausea and light sensitivity.
Pain is severe. HIT-6 score is 66.
Took topiramate 100 mg for 4 months at full dose with no benefit.
Took propranolol 80 mg for 3 months at full dose with no benefit.
Has never used a CGRP medicine. Referred for cognitive behavioral therapy.
No other migraine treatments will be used with it.
No swallowing or breathing disease, no known allergy to botulinum toxin, no clotting disorder.
Plan: onabotulinumtoxinA 155 units over 31 sites, 5 units per site, every 12 weeks.
Electronically signed by Dana Pretend, MD"""

type Row = dict[str, Any]


def ago(days: int) -> str:
    return (date.today() - timedelta(days=days)).isoformat()


class FakeEhr:
    def __init__(self, *, orders_need_patient: bool = False, token: str | None = None) -> None:
        self.orders_need_patient, self.token = orders_need_patient, token
        self.broken: set[str] = set()
        self.version = "4.0.1"
        self.rows: dict[str, list[Row]] = {}
        self.files: dict[str, tuple[str, bytes]] = {}
        self.asked: list[tuple[str, str]] = []
        for person in (NORA, OMAR, RUTH):
            self._person(person)
        self._notes()
        members = [{"entity": {"reference": f"Patient/{p[0]}"}} for p in (NORA, OMAR, RUTH)]
        self.put("Group", {"id": GROUP, "type": "person", "actual": True, "member": members})

    def __enter__(self) -> FakeEhr:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(self))
        self.url = f"http://127.0.0.1:{self.server.server_port}/fhir/r4"
        Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        ).start()
        return self

    def __exit__(self, *_: object) -> None:
        self.server.shutdown()
        self.server.server_close()

    def put(self, kind: str, row: Row) -> Row:
        """Adds a record, or replaces the one with the same id as a new version."""
        rows = self.rows.setdefault(kind, [])
        old = next((r for r in rows if r["id"] == row["id"]), None)
        version = int(old["meta"]["versionId"]) + 1 if old else 1
        made = {"resourceType": kind, **row, "meta": {"versionId": str(version)}}
        if old:
            rows[rows.index(old)] = made
        else:
            rows.append(made)
        return made

    def note(
        self, patient: str, name: str, title: str, text: str | bytes, *, days: int = 20,
        kind: str = "text/plain", signed: bool = True, status: str = "current", inline: bool = False,
    ) -> Row:  # fmt: skip
        content = text.encode() if isinstance(text, str) else text
        attachment: Row = {"contentType": kind}
        if inline:
            attachment["data"] = base64.b64encode(content).decode()
        else:
            self.files[name] = (kind, content)
            attachment["url"] = f"Binary/{name}"
        return self.put(
            "DocumentReference",
            {
                "id": name,
                "status": status,
                "docStatus": "final" if signed else "preliminary",
                "type": {"text": title},
                "subject": {"reference": f"Patient/{patient}"},
                "date": f"{ago(days)}T15:00:00Z",
                "author": [{"display": "Dana Pretend, MD"}],
                "content": [{"attachment": attachment}],
            },
        )

    def doctor_answers(self) -> Row:
        """The note Omar's doctor writes after staff asked."""
        return self.note(
            "omar", "omar-answer", "Addendum",
            "Patient: Omar Invented  Born: 11/02/1975\n"
            "Headache diary reviewed today: 19 headache days a month, 11 of them migraine days.\n"
            "Electronically signed by Dana Pretend, MD",
            days=0,
        )  # fmt: skip

    def _person(self, person: tuple[str, str, str, str]) -> None:
        patient, name, born, mrn = person
        given, family = name.split()
        about = {"subject": {"reference": f"Patient/{patient}"}}
        self.put(
            "Patient",
            {
                "id": patient,
                "name": [{"use": "official", "family": family, "given": [given, "Q"]}],
                "birthDate": born,
                "identifier": [{"type": {"coding": [{"code": "MR"}]}, "value": mrn}],
            },
        )
        plan = "Medicare Advantage HMO" if patient == "ruth" else "Medicare Part B"
        self.put(
            "Coverage",
            {
                "id": f"{patient}-coverage",
                "status": "active",
                "type": {"text": plan},
                "beneficiary": about["subject"],
                "period": {"start": "2020-01-01"},
                "payor": [{"display": "Medicare"}],
            },
        )
        system, _, code = BOTOX.partition("|")
        self.put(
            "MedicationRequest",
            {
                "id": f"{patient}-botox",
                "status": "active",
                "intent": "order",
                "medicationCodeableConcept": {
                    "text": "onabotulinumtoxinA 200 unit vial",
                    "coding": [{"system": system, "code": code}],
                },
                "authoredOn": ago(3),
                "dosageInstruction": [
                    {
                        "text": "155 units every 12 weeks",
                        "timing": {"event": [f"{ago(-30)}T14:00:00Z"]},
                    }
                ],
                **about,
            },
        )
        for drug in ("topiramate 100 MG", "propranolol 80 MG"):
            self.put(
                "MedicationRequest",
                {
                    "id": f"{patient}-{drug.split()[0]}",
                    "status": "stopped",
                    "intent": "order",
                    "medicationCodeableConcept": {"text": drug},
                    "authoredOn": "2024-02-01",
                    **about,
                },
            )
        coded = {"coding": [{"system": "http://hl7.org/fhir/sid/icd-10-cm", "code": "G43.709"}]}
        for name, state in (("Chronic migraine", "confirmed"), ("Epilepsy", "entered-in-error")):
            self.put(
                "Condition",
                {
                    "id": f"{patient}-{name.split()[0].lower()}",
                    "code": {"text": name, **coded},
                    "clinicalStatus": {"coding": [{"code": "active"}]},
                    "verificationStatus": {"coding": [{"code": state}]},
                    "onsetDateTime": "2022-05-01",
                    **about,
                },
            )
        self.put(
            "Observation",
            {
                "id": f"{patient}-hit6",
                "status": "final",
                "category": [{"coding": [{"code": "survey"}]}],
                "code": {"text": "HIT-6 total score"},
                "valueQuantity": {"value": 66, "unit": "points"},
                "effectiveDateTime": ago(20),
                **about,
            },
        )

    def _notes(self) -> None:
        full = "18 headache days a month, of which 12 are migraine days."
        self.note("nora", "nora-visit", "Neurology visit", HISTORY.format(name="Nora Example", born="03/14/1968", days=full))  # fmt: skip
        self.note("nora", "nora-therapy", "Therapy referral", "<html><body><h1>Referral</h1><p>Patient: Nora Example Born: 03/14/1968</p><p>Referred for biofeedback.</p></body></html>", kind="text/html", days=40)  # fmt: skip
        fax = one_page(["Patient: Nora Example  Born: 03/14/1968", "HIT-6 score 66 on review."])
        self.note("nora", "nora-fax", "Outside record", fax, kind="application/pdf", days=60)
        self.note("nora", "nora-wrong", "Neurology visit", "Patient: Nora Example  Born: 03/14/1968\n3 headache days a month.", status="entered-in-error")  # fmt: skip
        self.note("nora", "nora-draft", "Phone call", "Patient: Nora Example  Born: 03/14/1968\nReports 14 migraine days a month.", signed=False, days=5)  # fmt: skip
        vague = "Headaches most days. Migraines are frequent."
        self.note("omar", "omar-visit", "Neurology visit", HISTORY.format(name="Omar Invented", born="11/02/1975", days=vague), inline=True)  # fmt: skip
        self.note("ruth", "ruth-visit", "Neurology visit", HISTORY.format(name="Ruth Madeup", born="06/30/1950", days=full))  # fmt: skip

    def search(self, kind: str, query: dict[str, str]) -> list[Row] | None:
        """None when this EHR refuses the search."""
        rows = self.rows.get(kind, [])
        if patient := query.get("patient"):
            owner = {"Coverage": "beneficiary", "AllergyIntolerance": "patient"}.get(
                kind, "subject"
            )
            rows = [r for r in rows if r[owner]["reference"] == f"Patient/{patient}"]
        elif kind == "Patient":
            rows = [r for r in rows if r["identifier"][0]["value"] == query.get("identifier")]
        elif self.orders_need_patient or "code" not in query:
            return None
        if wanted := query.get("code"):
            rows = [r for r in rows if set(wanted.split(",")) & order_codes(r)]
        return rows


def order_codes(row: Row) -> set[str]:
    concept = row.get("code") or row.get("medicationCodeableConcept") or {}
    return {f"{c['system']}|{c['code']}" for c in concept.get("coding", [])}


def handler_for(ehr: FakeEhr) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_: Any) -> None:
            pass

        def do_GET(self) -> None:
            ehr.asked.append(("GET", self.path))
            if ehr.token and self.headers["Authorization"] != f"Bearer {ehr.token}":
                return self.send(401, {})
            parts = urlsplit(self.path)
            kind, _, record = parts.path.removeprefix("/fhir/r4/").partition("/")
            if kind in ehr.broken:
                return self.send(503, {})
            if kind == "metadata":
                return self.send(
                    200, {"resourceType": "CapabilityStatement", "fhirVersion": ehr.version}
                )
            if kind == "Binary" and record in ehr.files:
                media, content = ehr.files[record]
                return self.reply(200, media, content)
            if record:
                row = next((r for r in ehr.rows.get(kind, []) if r["id"] == unquote(record)), None)
                return self.send(200 if row else 404, row or {})
            query = {name: values[0] for name, values in parse_qs(parts.query).items()}
            rows = ehr.search(kind, query)
            if rows is None:
                return self.send(400, {"resourceType": "OperationOutcome"})
            start = int(query.get("page", 0))
            link = []
            if start + PAGE < len(rows):
                more = urlencode(query | {"page": str(start + PAGE)})
                link = [{"relation": "next", "url": f"{ehr.url}/{kind}?{more}"}]
            entry = [{"resource": row} for row in rows[start : start + PAGE]]
            return self.send(200, {"resourceType": "Bundle", "link": link, "entry": entry})

        def send(self, status: int, body: Row) -> None:
            self.reply(status, "application/fhir+json", json.dumps(body).encode())

        def reply(self, status: int, media: str, content: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", media)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    return Handler
