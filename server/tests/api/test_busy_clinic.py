"""Several people saving at once must never block each other for good."""

from concurrent.futures import ThreadPoolExecutor
from time import monotonic

from fastapi.testclient import TestClient

from prior_auth.api.app import create_app
from prior_auth.config import Settings
from tests.api.conftest import HEADERS, login
from tests.api.test_review import HEADACHE, MIGRAINE, SCORE, Desk

SECONDS = 4


def test_working_and_signing_in_at_once(settings: Settings) -> None:
    app = create_app(settings)
    with TestClient(app, headers=HEADERS) as first:
        until = monotonic() + SECONDS

        def work(patient: str) -> set[int]:
            client = TestClient(app, headers=HEADERS)
            client.post("/api/session", json=login(client, "priya"))
            desk, seen = Desk(client, patient), set()
            while monotonic() < until:
                for title in (MIGRAINE, HEADACHE, SCORE):
                    done = desk.item(title)["settled_by"] is not None
                    answer = desk.act(title, "reopen" if done else "confirm")
                    seen.add(answer.status_code)
            return seen

        def sign_in(_: int) -> set[int]:
            seen = set()
            while monotonic() < until:
                client = TestClient(app, headers=HEADERS)
                seen.add(client.post("/api/session", json=login(client, "priya")).status_code)
            return seen

        first.get("/api/health")
        with ThreadPoolExecutor(5) as pool:
            working = pool.map(work, ("John Doe", "George Fictional"))
            signing = pool.map(sign_in, range(3))
            assert set().union(*working) == {200}
            assert set().union(*signing) == {204}
