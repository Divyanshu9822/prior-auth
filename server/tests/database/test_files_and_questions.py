import pytest

from tests.database.caller import Caller

ADD_FILE = """insert into stored_file (clinic_id, patient_id, kind, media_type, bytes, sha256, key_name, state)
  values ('{%s}', '{%s}', '%s', '%s', 9, 'new', 'k1', '%s')"""
ADD_DOCUMENT = """insert into document (clinic_id, patient_id, source, title, file_id, added_by, usable)
  values ('{clinic}', '{mary}', 'upload', 'fax', '{spare_file}', '{%s}', '%s')"""
ASK = """with q as (insert into doctor_question (id, request_id, patient_id, clinic_id, wording, written_by)
    values ('{version}', '{mary_request}', '{mary}', '{clinic}', 'q', '{priya}') returning id)
  insert into doctor_question_item (question_id, request_id, patient_id, clinic_id, item_id)
  select id, '{mary_request}', '{mary}', '{clinic}', '{migraine_days}' from q"""
CLOSE = "update doctor_question_item set outcome = '%s', closed_at = now(), closed_by = %s, document_id = %s where request_id = '{mary_request}'"

WORKER_CLOSE = "update doctor_question_item set outcome = '%s', closed_at = now(), document_id = %s where request_id = '{mary_request}'"


@pytest.mark.parametrize(
    "command",
    [
        ADD_FILE % ("clinic", "mary", "document", "application/zip", "saving"),
        ADD_FILE % ("clinic", "mary", "document", "application/pdf", "ready"),
        ADD_FILE % ("clinic", "mary", "package", "application/pdf", "ready"),
        """insert into package (request_id, patient_id, clinic_id, number, file_id, pages, fingerprint, built_by)
           values ('{mary_request}', '{mary}', '{clinic}', 1, '{mary_package}', 1, 'seal', '{priya}')""",
        ADD_FILE % ("clinic", "otto", "document", "application/pdf", "saving"),
        ADD_FILE % ("other_clinic", "otto", "document", "application/pdf", "saving"),
        ADD_DOCUMENT % ("priya", "yes"),
        ADD_DOCUMENT % ("dana", "checking"),
        "update document set usable = 'yes' where id = '{unchecked}'",
        "delete from stored_file",
        "delete from document",
    ],
)
def test_specialist_cannot(caller: Caller, command: str) -> None:
    caller.become("priya")
    assert caller.is_refused(command)


def test_upload_is_used_only_after_the_reader_clears_it(caller: Caller) -> None:
    caller.become("priya")
    assert caller.run(ADD_FILE % ("clinic", "mary", "document", "application/pdf", "saving"))
    assert caller.run(ADD_DOCUMENT % ("priya", "checking"))
    caller.become("reader")
    assert caller.run("update document set usable = 'yes' where id = '{unchecked}'")
    assert caller.is_refused(
        "update document set usable = 'wrong_patient' where id = '{unchecked}'"
    )


def test_the_reader_never_overrules_a_person(caller: Caller) -> None:
    caller.become("priya")
    assert caller.run("update document set usable = 'wrong_patient' where id = '{unchecked}'")
    caller.become("reader")
    assert caller.is_refused("update document set usable = 'yes' where id = '{unchecked}'")
    assert caller.is_refused("update document set signed = 'yes' where id = '{mary_note}'")


def test_reader_cannot_open_packages(caller: Caller) -> None:
    caller.become("reader")
    assert caller.is_refused("select from stored_file where kind = 'package'")


def test_one_open_question_per_item(caller: Caller) -> None:
    caller.become("priya")
    assert caller.run(ASK)
    assert caller.is_refused(ASK.replace("{version}", "{checklist}"))


@pytest.mark.parametrize(
    "command",
    [
        CLOSE % ("answered", "'{priya}'", "null"),
        CLOSE % ("answered", "'{priya}'", "'{john_note}'"),
        CLOSE % ("cannot_confirm", "'{dana}'", "null"),
        CLOSE % ("cannot_confirm", "null", "null"),
    ],
)
def test_question_cannot_be_closed_wrongly(caller: Caller, command: str) -> None:
    caller.become("priya")
    caller.run(ASK)
    assert caller.is_refused(command)


def test_only_a_person_records_that_the_doctor_cannot_confirm(caller: Caller) -> None:
    caller.become("priya")
    caller.run(ASK)
    caller.become("worker")
    assert caller.is_refused(WORKER_CLOSE % ("cannot_confirm", "null"))
    caller.become("priya")
    assert caller.run(CLOSE % ("cannot_confirm", "'{priya}'", "null"))
    assert caller.is_refused(CLOSE % ("withdrawn", "'{priya}'", "null"))


def test_worker_closes_a_question_with_the_new_note(caller: Caller) -> None:
    caller.become("priya")
    caller.run(ASK)
    caller.become("worker")
    assert caller.run(WORKER_CLOSE % ("answered", "'{mary_note}'"))
