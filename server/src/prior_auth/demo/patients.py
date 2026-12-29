"""Twelve made-up patients, each showing one situation. Days are counted from today."""

from typing import Literal, NamedTuple


class Sent(NamedTuple):
    day: int
    method: str = "portal"


class Decided(NamedTuple):
    outcome: str
    day: int
    number: str
    reasons: str | None = None


class DemoPatient(NamedTuple):
    name: str
    born: str
    mrn: str
    treated_in: int
    status: str
    owner: str
    round: Literal["first", "repeat"] = "first"
    confirmed: bool = False
    all_items: str = "found"
    items: dict[str, str] = {}  # noqa: RUF012
    question: tuple[str, str, int] | None = None
    sent: Sent | None = None
    decided: Decided | None = None


PRIYA, DANA = "Priya Demo", "Dana Demo"

PATIENTS = [
    # The approval runs out before the treatment.
    DemoPatient(
        "Karen Testcase", "1950-10-11", "DEMO-20", 6, "approved", DANA, confirmed=True,
        sent=Sent(-120), decided=Decided("approved", -115, "DEMO-0417"),
    ),
    # One fact is missing.
    DemoPatient(
        "Mary Sample", "1951-08-22", "DEMO-32", 8, "needs_review", PRIYA,
        items={"migraine_days": "missing"},
    ),
    # The only note is not signed, so nothing counts yet.
    DemoPatient(
        "James Demo", "1949-05-17", "DEMO-88", 10, "needs_review", DANA, all_items="unclear"
    ),
    DemoPatient(
        "George Fictional", "1953-12-02", "DEMO-51", 13, "ready", PRIYA, confirmed=True
    ),
    DemoPatient(
        "William Mock", "1950-07-25", "DEMO-67", 14, "sent", DANA, confirmed=True,
        sent=Sent(-6, "fax"),
    ),
    # Two notes from the same day disagree.
    DemoPatient(
        "Robert Test", "1955-01-30", "DEMO-45", 16, "needs_review", PRIYA,
        items={"headache_days": "unclear"},
    ),
    # The doctor was asked and has not answered.
    DemoPatient(
        "Susan Trial", "1956-02-06", "DEMO-94", 17, "waiting_for_doctor", PRIYA, confirmed=True,
        items={"daily_life_score": "missing"},
        question=(
            "daily_life_score",
            "When was the HIT-6 score of 64 in your last visit note measured? Please add the date "
            "to the record. If this is not known or cannot be determined, please say so.",
            -6,
        ),
    ),
    DemoPatient(
        "Thea Sandbox", "1954-09-19", "DEMO-73", 20, "needs_review", DANA, round="repeat",
        items={"better_with_cgrp": "not_needed"},
    ),
    DemoPatient("John Doe", "1957-04-12", "DEMO-39", 22, "needs_review", PRIYA),
    # One page belongs to another patient.
    DemoPatient(
        "Linda Example", "1952-02-09", "DEMO-26", 24, "needs_review", PRIYA,
        items={"two_medicines": "unclear"},
    ),
    DemoPatient(
        "Patricia Specimen", "1952-03-14", "DEMO-58", 29, "not_approved", PRIYA, confirmed=True,
        sent=Sent(-13),
        decided=Decided(
            "not_approved", -8, "DEMO-0533",
            "Headache and migraine days appear only in a patient diary, not in a clinician's note.",
        ),
    ),
    DemoPatient(
        "Barbara Placeholder", "1948-11-28", "DEMO-81", 36, "approved", DANA, confirmed=True,
        sent=Sent(-20), decided=Decided("approved", -15, "DEMO-0541"),
    ),
]  # fmt: skip
