"""Fills an empty demo database. It runs as the owner and refuses to touch a real one."""

import hashlib
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg.types.json import Jsonb

from prior_auth.access.passwords import hash_password
from prior_auth.audit.chain import FIELDS, FIRST, Entry, seal
from prior_auth.clinics.setup import add_clinic
from prior_auth.config import Settings
from prior_auth.demo.checklist import add_botox
from prior_auth.demo.patients import PATIENTS, DemoPatient
from prior_auth.demo.pdf import one_page
from prior_auth.demo.people import CLINIC, DEMO_PASSWORD, PEOPLE
from prior_auth.demo.policy_change import add_policy_change
from prior_auth.demo.records import RECORDS, Found, Page, Record
from prior_auth.documents.files import DiskFiles, FileStore
from prior_auth.packages.contents import PAGES, contents
from prior_auth.packages.pdf import build
from prior_auth.proof.closest import closest, place
from prior_auth.proof.facts import Item
from prior_auth.proof.facts import Page as page_facts
from prior_auth.proof.rules import check_in

NOT_USED = "No CGRP medicine is used."
LOOKED_IN = ["Visit notes", "Diagnoses and medicines", "Test results and scores", "Scanned files"]
TREATMENT, REGION = "botox_chronic_migraine", "J15"

type Conn = Connection[DictRow]


def load_demo(settings: Settings) -> None:
    if settings.mode != "demo":
        raise SystemExit("The demo clinic can only be added in demo mode.")
    files = DiskFiles(settings.files_dir, settings.app_keys / "file_keys")
    with psycopg.connect(settings.owner_database, row_factory=dict_row) as conn:
        mode = conn.execute("select mode from instance").fetchone()
        if not mode or mode["mode"] != "demo":
            raise SystemExit("This is not a demo database.")
        conn.execute("set role prior_auth_owner")
        if conn.execute("select from clinic").fetchone() is None:
            DemoClinic(conn, files, settings.history_key, settings.library_dir).build()
            print("The demo clinic is ready.")


class DemoClinic:
    def __init__(self, conn: Conn, files: FileStore, history_key: bytes, library: Path) -> None:
        self.conn, self.files, self.history_key = conn, files, history_key
        self.library = library
        self.today = date.today()
        self.staff: dict[str, UUID] = {}
        self.history: list[tuple[datetime, Entry]] = []

    def build(self) -> None:
        self.clinic = add_clinic(self.conn, CLINIC, "America/New_York")
        self._add_staff()
        self.version = add_botox(
            self.conn,
            self.library,
            clinic=self.clinic,
            written_by=self.staff["Marcus Demo"],
            approved_by=self.staff["Elena Demo"],
        )
        self.items = self.conn.execute(
            "select id, item_key, applies_to, title, wording, rule from checklist_item where version_id = %s",
            [self.version],
        ).fetchall()
        for patient in PATIENTS:
            self._add_patient(patient)
        add_policy_change(
            self.conn,
            clinic=self.clinic,
            written_by=self.staff["Marcus Demo"],
            approved_by=self.staff["Elena Demo"],
        )
        self._write_history()

    def _day(self, offset: int) -> date:
        """Moves weekends to the next Monday, or back to Friday for days in the past."""
        day = self.today + timedelta(days=offset)
        extra = day.weekday() - 4
        if extra <= 0:
            return day
        return day + timedelta(days=3 - extra) if offset > 0 else day - timedelta(days=extra)

    def _at(self, offset: int, hour: int, minute: int = 0) -> datetime:
        # 13:00 UTC is 8 or 9 in the morning at the clinic.
        moment = datetime.combine(self._day(offset), time(hour + 5, minute), UTC)
        return min(moment, datetime.now(UTC))

    def _add_staff(self) -> None:
        password = hash_password(DEMO_PASSWORD)
        for person in PEOPLE:
            user_id = self.staff[person.name] = uuid4()
            self.conn.execute(
                """insert into app_user (id, clinic_id, name, email, password_hash)
                   values (%s, %s, %s, %s, %s)""",
                [user_id, self.clinic, person.name, person.email, password],
            )
            for role in person.roles:
                self.conn.execute("insert into user_role values (%s, %s)", [user_id, role])
                self._happened(
                    self._at(-30, 9), "account", f"role_given:{role}",
                    target_kind="user", target_id=user_id,
                )  # fmt: skip

    def _happened(self, at: datetime, area: Any, action: str, **more: Any) -> None:
        entry = Entry(
            area=area,
            action=action,
            clinic_id=self.clinic,
            actor_kind="user" if more.get("actor_id") else "system",
            **more,
        )
        self.history.append((at, entry))

    def _add_patient(self, p: DemoPatient) -> None:
        patient, request, owner = uuid4(), uuid4(), self.staff[p.owner]
        self.conn.execute(
            """insert into patient (id, clinic_id, ehr_id, mrn, name, born)
               values (%s, %s, %s, %s, %s, %s)""",
            [patient, self.clinic, f"demo-{p.mrn}", p.mrn, p.name, p.born],
        )
        self.conn.execute(
            """insert into request (id, clinic_id, patient_id, ehr_order_id, treatment, region, round,
                 planned_on, approval_needed, approval_reason, status, checklist_version_id, assigned_to)
               values (%s, %s, %s, %s, %s, %s, %s, %s, 'yes', %s, %s, %s, %s)""",
            [
                request, self.clinic, patient, f"order-{p.mrn}", TREATMENT, REGION, p.round,
                self._day(p.treated_in), "Original Medicare, hospital outpatient, listed codes",
                p.status, self.version, owner,
            ],
        )  # fmt: skip
        about = {"patient_id": patient, "request_id": request}
        read_on = min([-8, *([p.sent.day - 2] if p.sent else [])])
        self._happened(self._at(read_on, 8), "access", "record_read", **about)
        self._happened(self._at(read_on, 8, 2), "request", "checklist_filled", **about)
        record = RECORDS[p.name]
        pages = {key: self._add_page(patient, page) for key, page in record.pages.items()}
        for item in self.items:
            if item["applies_to"] in ("both", p.round):
                self._add_result(p, item, patient, request, owner, record, pages)
        if p.question:
            self._ask(p, patient, request, owner)
        if p.sent:
            self._send(p, patient, request, owner)

    def _add_page(self, patient: UUID, page: Page) -> UUID:
        document, content = uuid4(), one_page([page.title, *page.text.split("\n")])
        file_id = self._save_file(patient, "document", content)
        self.conn.execute(
            """insert into document (id, clinic_id, patient_id, source, ehr_ref, title, written_on,
                 author, signed, usable, file_id)
               values (%s, %s, %s, 'ehr', %s, %s, %s, %s, %s, %s, %s)""",
            [
                document, self.clinic, patient, f"DocumentReference/demo-{document}", page.title,
                self._day(page.day), page.author, "yes" if page.author else "no", page.usable, file_id,
            ],
        )  # fmt: skip
        self.conn.execute(
            """insert into document_page (document_id, patient_id, clinic_id, number, body, cleared, reader)
               values (%s, %s, %s, 1, %s, %s, 'demo')""",
            [document, patient, self.clinic, page.text, page.usable == "yes"],
        )
        return document

    def _add_result(
        self, p: DemoPatient, item: DictRow, patient: UUID, request: UUID, owner: UUID,
        record: Record, pages: dict[str, UUID],
    ) -> None:  # fmt: skip
        status = p.items.get(item["item_key"], p.all_items)
        waived = status == "not_needed"
        settled = waived or (p.confirmed and status == "found")
        at = self._at(-7, 10) if not p.sent else self._at(p.sent.day, 9)
        self.conn.execute(
            """insert into item_result (request_id, patient_id, clinic_id, checklist_version_id,
                 item_id, status, looked_in, closest) values (%s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                request,
                patient,
                self.clinic,
                self.version,
                item["id"],
                "missing" if waived else status,
                Jsonb(LOOKED_IN),
                self._closest(item, record, pages) if status == "missing" else None,
            ],
        )
        for found in (
            [] if waived or status == "missing" else record.found.get(item["item_key"], [])
        ):
            self.conn.execute(
                """insert into proof (request_id, item_id, patient_id, clinic_id, document_id,
                     page_number, quote, value, found_by, state, decided_by, decided_at)
                   values (%s, %s, %s, %s, %s, 1, %s, %s, 'code', %s, %s, %s)""",
                [
                    request, item["id"], patient, self.clinic, pages[found.page], found.quote,
                    Jsonb(self._value(found)), "accepted" if settled else "suggested",
                    owner if settled else None, at if settled else None,
                ],
            )  # fmt: skip
        if settled:
            self.conn.execute(
                """update item_result set status = %s, settled_by = %s, settled_at = %s, settle_note = %s
                   where request_id = %s and item_id = %s""",
                [status, owner, at, NOT_USED if waived else None, request, item["id"]],
            )

    def _closest(self, item: DictRow, record: Record, pages: dict[str, UUID]) -> Jsonb | None:
        wanted = Item(
            item["id"], item["item_key"], item["title"], item["wording"], check_in(item["rule"])
        )
        shown = [
            page_facts(pages[key], 1, page.text, written_on=self._day(page.day))
            for key, page in record.pages.items() if page.usable == "yes"
        ]  # fmt: skip
        near = place(closest(wanted, shown))
        return Jsonb(near) if near else None

    def _value(self, found: Found) -> dict[str, Any]:
        value: dict[str, Any] = {"text": found.value}
        return value | {"number": found.number, "when": found.page} if found.number else value

    def _ask(self, p: DemoPatient, patient: UUID, request: UUID, owner: UUID) -> None:
        assert p.question is not None  # noqa: S101
        key, wording, day = p.question
        item = next(i["id"] for i in self.items if i["item_key"] == key)
        question, at = uuid4(), self._at(day, 11, 12)
        self.conn.execute(
            """insert into doctor_question
                 (id, request_id, patient_id, clinic_id, wording, written_by, copied_at)
               values (%s, %s, %s, %s, %s, %s, %s)""",
            [question, request, patient, self.clinic, wording, owner, at],
        )
        self.conn.execute(
            """insert into doctor_question_item
                 (question_id, request_id, patient_id, clinic_id, item_id)
               values (%s, %s, %s, %s, %s)""",
            [question, request, patient, self.clinic, item],
        )
        self._happened(
            at, "request", "question_copied",
            actor_id=owner, patient_id=patient, request_id=request,
        )  # fmt: skip

    def _send(self, p: DemoPatient, patient: UUID, request: UUID, owner: UUID) -> None:
        assert p.sent is not None  # noqa: S101
        package, sent_at = uuid4(), self._at(p.sent.day, 10, 41)
        found = contents(self.conn, request)
        assert found  # noqa: S101
        pages = self.conn.execute(PAGES, [request]).fetchall()
        content, outline = build(found, pages, {}, made_up=True)
        file_id = self._save_file(patient, "package", content)
        self.conn.execute(
            """insert into package (id, request_id, patient_id, clinic_id, number, file_id, pages,
                 outline, fingerprint, built_by, built_at) values (%s, %s, %s, %s, 1, %s, %s, %s, %s, %s, %s)""",
            [
                package,
                request,
                patient,
                self.clinic,
                file_id,
                len(outline),
                Jsonb(outline),
                found.fingerprint,
                owner,
                sent_at,
            ],
        )
        self.conn.execute(
            """insert into submission (request_id, clinic_id, package_id, method, sent_on, recorded_by)
               values (%s, %s, %s, %s, %s, %s)""",
            [request, self.clinic, package, p.sent.method, sent_at.date(), owner],
        )
        about = {"actor_id": owner, "patient_id": patient, "request_id": request}
        self._happened(sent_at, "request", f"sent:{p.sent.method}", **about)
        if p.decided:
            at = self._at(p.decided.day, 14, 5)
            self.conn.execute(
                """insert into decision (request_id, clinic_id, outcome, tracking_number, decided_on,
                     reasons, recorded_by) values (%s, %s, %s, %s, %s, %s, %s)""",
                [
                    request, self.clinic, p.decided.outcome, p.decided.number, at.date(),
                    p.decided.reasons, owner,
                ],
            )  # fmt: skip
            self._happened(at, "request", f"decided:{p.decided.outcome}", **about)

    def _save_file(self, patient: UUID, kind: str, content: bytes) -> UUID:
        file_id, name = uuid4(), uuid4()
        self.conn.execute(
            """insert into stored_file (id, clinic_id, patient_id, kind, object_key, media_type, bytes,
                 sha256, key_name) values (%s, %s, %s, %s, %s, 'application/pdf', %s, %s, %s)""",
            [
                file_id, self.clinic, patient, kind, name, len(content),
                hashlib.sha256(content).digest(), self.files.key_name,
            ],
        )  # fmt: skip
        self.files.save(name, content)
        self.conn.execute("update stored_file set state = 'ready' where id = %s", [file_id])
        return file_id

    def _write_history(self) -> None:
        previous = FIRST
        for at, entry in sorted(self.history, key=lambda pair: pair[0]):
            values = {name: getattr(entry, name) for name in FIELDS}
            code = seal(self.history_key, previous, at, values)
            values |= {"at": at, "previous_hash": previous, "hash": code}
            names = ", ".join(values)
            marks = ", ".join(f"%({name})s" for name in values)
            self.conn.execute(f"insert into audit_event ({names}) values ({marks})", values)  # noqa: S608
            previous = code
