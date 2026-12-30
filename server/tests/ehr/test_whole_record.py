"""A made-up EHR, the real reader and the real queue together: are the notes really used?"""

from collections.abc import Callable
from typing import Any

import psycopg

from prior_auth.config import Settings
from prior_auth.db import open_pool
from prior_auth.documents.pages import Page
from prior_auth.documents.reader import Reader
from prior_auth.worker import run
from prior_auth.worker.desk import Desk


def test_the_notes_of_an_order_can_be_used(
    desk: Desk,
    settings: Settings,
    owner: psycopg.Connection[Any],
    parse: Callable[[bytes, str], list[Page]],
) -> None:
    run.add_due_jobs(desk, run.DUE[:1])
    pool = open_pool(settings.reader_database, 1)
    reader = Reader(pool, desk.files, settings.history_key, parse)
    while run.run_once(desk) or reader.run_once():
        pass
    pool.close()
    rows = owner.execute(
        """select d.title, d.usable from document d join patient p on p.id = d.patient_id
           where p.mrn = 'TEST-01'"""
    ).fetchall()
    assert len(rows) == 5
    assert {row["usable"] for row in rows} == {"yes"}


def test_a_file_that_names_someone_else_is_not_used(
    desk: Desk, settings: Settings, owner: psycopg.Connection[Any]
) -> None:
    """The pages say nothing, but the title of the file does."""
    run.add_due_jobs(desk, run.DUE[:1])
    page = Page("18 headache days a month.", b"x", "note", ["Patient: Pat Elsewhere"])
    pool = open_pool(settings.reader_database, 1)
    reader = Reader(pool, desk.files, settings.history_key, lambda *_: [page])
    while run.run_once(desk) or reader.run_once():
        pass
    pool.close()
    rows = owner.execute(
        """select d.usable from document d join patient p on p.id = d.patient_id
           where p.mrn = 'TEST-01' and d.ehr_ref like 'DocumentReference/%'"""
    ).fetchall()
    assert [row["usable"] for row in rows] == ["wrong_patient"] * 4
