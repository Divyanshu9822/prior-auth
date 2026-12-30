from typing import Any

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection

from tests.api.conftest import SignIn
from tests.api.test_starting import new


class Queue:
    """Moves jobs along by hand, so each step can be looked at."""

    def __init__(self, client: TestClient, owner: Connection[Any]) -> None:
        self.client, self.owner = client, owner

    def start(self, mrn: str) -> str:
        made = self.client.post("/api/requests", json=new(self.client, mrn=mrn, name=f"Test {mrn}"))
        assert made.status_code == 201, made.text
        request = str(made.json()["id"])
        self.set(request, "fetch_record", "kind = 'find_proof'")
        return request

    def add(self, request: str, kind: str, state: str = "waiting") -> None:
        self.owner.execute(
            """insert into job (kind, same_work_key, clinic_id, patient_id, request_id, state)
               select %s, gen_random_uuid()::text, clinic_id, patient_id, id, %s from request
               where id = %s""",
            [kind, state, request],
        )

    def set(self, request: str, kind: str, change: str) -> None:
        self.owner.execute(
            f"update job set {change} where request_id = %s and kind = %s",  # type: ignore[arg-type]
            [request, kind],
        )

    def look(self) -> dict[str, Any]:
        answer = self.client.get("/api/background")
        assert answer.status_code == 200, answer.text
        found: dict[str, Any] = answer.json()
        return found

    def step(self, request: str) -> dict[str, Any] | None:
        return next((r for r in self.look()["running"] if r["request_id"] == request), None)


@pytest.fixture
def queue(signed_in: SignIn, owner: Connection[Any]) -> Queue:
    return Queue(signed_in("priya"), owner)


def test_each_request_shows_its_place_in_line(queue: Queue) -> None:
    first, second = queue.start("BG-1"), queue.start("BG-2")
    assert (queue.step(first) or {})["ahead"] == 0
    assert (queue.step(second) or {})["ahead"] == 1
    queue.set(first, "find_proof", "state = 'running'")
    step = queue.step(first) or {}
    assert (step["step"], step["state"]) == ("search", "running")
    assert (queue.step(second) or {})["ahead"] == 1


def test_a_long_reading_does_not_count_for_the_search(queue: Queue) -> None:
    first, second = queue.start("BG-1"), queue.start("BG-2")
    queue.set(first, "find_proof", "kind = 'fetch_record', state = 'running'")
    assert (queue.step(first) or {})["step"] == "read"
    assert (queue.step(second) or {})["ahead"] == 0


def test_files_are_counted(queue: Queue) -> None:
    request = queue.start("BG-1")
    with queue.owner.transaction():
        for state in ("done", "done", "running", "waiting"):
            queue.add(request, "read_document", state)
    step = queue.step(request) or {}
    assert (step["step"], step["done"], step["total"]) == ("check", 2, 4)


def test_a_failure_stays_and_a_new_try_replaces_it(queue: Queue) -> None:
    request = queue.start("BG-1")
    queue.set(request, "find_proof", "attempt = 1")
    assert (queue.step(request) or {})["state"] == "again"
    queue.set(request, "find_proof", "state = 'failed', ended_at = now() - interval '3 hours'")
    queue.owner.execute("update request set status = 'needs_review' where id = %s", [request])
    assert [(r["request_id"], r["failed"]) for r in queue.look()["ended"]] == [(request, True)]
    queue.add(request, "find_proof")
    assert queue.look()["ended"] == []


def test_a_finished_one_is_news_for_an_hour(queue: Queue) -> None:
    request = queue.start("BG-1")
    queue.owner.execute("update request set status = 'needs_review' where id = %s", [request])
    queue.set(request, "find_proof", "state = 'done', ended_at = now()")
    assert [r["request_id"] for r in queue.look()["ended"]] == [request]
    queue.set(request, "find_proof", "ended_at = now() - interval '2 hours'")
    assert queue.look()["ended"] == []


def test_names_come_only_on_request(queue: Queue) -> None:
    request = queue.start("BG-1")
    assert "Test BG-1" not in queue.client.get("/api/background").text
    assert queue.client.get("/api/background/patients").json()[request] == "Test BG-1"


def test_administrators_see_none_of_it(signed_in: SignIn) -> None:
    client = signed_in("alex")
    assert client.get("/api/background").status_code == 403
    assert client.get("/api/background/patients").status_code == 403


def test_a_screen_that_asks_by_itself_does_not_keep_the_session(queue: Queue) -> None:
    def last_seen() -> Any:
        row = queue.owner.execute("select max(last_seen_at) as at from session").fetchone()
        assert row
        return row["at"]

    queue.owner.execute("update session set last_seen_at = now() - interval '10 minutes'")
    before = last_seen()
    queue.client.get("/api/background", headers={"X-By-Itself": "1"})
    assert last_seen() == before
    queue.client.get("/api/background")
    assert last_seen() > before
